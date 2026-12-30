(function () {
  var LETTERS = ["A", "B", "C", "D"];

  function renderHtml(win, raw, isOption) {
    if (isOption && win) {
      if (win.PePrintRender && win.PePrintRender.optionBlocksHtml) {
        return win.PePrintRender.optionBlocksHtml(raw || "");
      }
      if (win.PeOptionRender) return win.PeOptionRender.html(raw || "", win.KpssMathRender);
    }
    if (win && win.PePrintRender && win.PePrintRender.richBlocksHtml) {
      return win.PePrintRender.richBlocksHtml(raw || "");
    }
    if (win && win.KpssMathRender && win.KpssMathRender.examDocumentHtml) {
      return win.KpssMathRender.examDocumentHtml(raw || "");
    }
    return null;
  }

  function setMathEl(win, el, raw) {
    if (!el) return false;
    var text = raw || "";
    el.setAttribute("data-raw", text);
    var html = renderHtml(win, text, el.classList.contains("opt-text"));
    if (html === null) {
      el.textContent = text;
      return false;
    }
    el.innerHTML = html;
    return true;
  }

  function findOptionItem(list, letter) {
    var items = list.querySelectorAll("li");
    for (var i = 0; i < items.length; i++) {
      var letEl = items[i].querySelector(".let");
      if (letEl && letEl.textContent.trim().replace(/\)$/, "") === letter) {
        return items[i];
      }
    }
    return null;
  }

  function ensureOptionItem(doc, list, letter) {
    var existing = findOptionItem(list, letter);
    if (existing) return existing;
    var li = doc.createElement("li");
    var letSpan = doc.createElement("span");
    letSpan.className = "let";
    letSpan.textContent = letter + ")";
    var textSpan = doc.createElement("span");
    textSpan.className = "opt-text";
    textSpan.setAttribute("data-math", "");
    li.appendChild(letSpan);
    li.appendChild(doc.createTextNode(" "));
    li.appendChild(textSpan);
    var idx = LETTERS.indexOf(letter);
    var inserted = false;
    for (var j = idx + 1; j < LETTERS.length; j++) {
      var next = findOptionItem(list, LETTERS[j]);
      if (next) {
        list.insertBefore(li, next);
        inserted = true;
        break;
      }
    }
    if (!inserted) list.appendChild(li);
    return li;
  }

  function previewSrc(imgEl) {
    if (!imgEl || imgEl.hidden) return "";
    return (imgEl.getAttribute("src") || "").trim();
  }

  function ensureStemSlot(doc, main, cls, refNode, before) {
    var el = main.querySelector("." + cls);
    if (el) return el;
    el = doc.createElement("div");
    el.className = "q-stem " + cls;
    el.setAttribute("data-math", "");
    if (refNode && refNode.parentNode === main) {
      if (before) main.insertBefore(el, refNode);
      else if (refNode.nextSibling) main.insertBefore(el, refNode.nextSibling);
      else main.appendChild(el);
    } else {
      main.appendChild(el);
    }
    return el;
  }

  function syncStemImages(doc, src1, src2) {
    var main = doc.querySelector(".q-main");
    if (!main) return null;
    var wrap = main.querySelector(".q-images");
    if (!wrap) {
      wrap = doc.createElement("div");
      wrap.className = "q-images";
      var aboveNode = main.querySelector(".q-stem-above, .q-stem");
      if (aboveNode && aboveNode.nextSibling) {
        main.insertBefore(wrap, aboveNode.nextSibling);
      } else if (aboveNode) {
        main.appendChild(wrap);
      } else {
        main.insertBefore(wrap, main.firstChild);
      }
    }
    function syncOne(field, src) {
      var box = wrap.querySelector('.q-image[data-image-field="' + field + '"]');
      if (!src) {
        if (box) box.hidden = true;
        return false;
      }
      if (!box) {
        box = doc.createElement("div");
        box.className = "q-image";
        box.setAttribute("data-image-field", field);
        box.setAttribute("data-img-w", "0");
        box.setAttribute("data-img-x", "0");
        box.setAttribute("data-img-y", "0");
        var frame = doc.createElement("div");
        frame.className = "q-image-frame";
        var img = doc.createElement("img");
        img.alt = "";
        img.setAttribute("data-image-field", field);
        frame.appendChild(img);
        box.appendChild(frame);
        if (field === "image" && wrap.firstChild) {
          wrap.insertBefore(box, wrap.firstChild);
        } else {
          wrap.appendChild(box);
        }
      }
      var targetImg = box.querySelector("img");
      if (targetImg && targetImg.getAttribute("src") !== src) {
        targetImg.setAttribute("src", src);
      }
      box.hidden = false;
      return true;
    }
    var has1 = syncOne("image", src1);
    var has2 = syncOne("image_2", src2);
    wrap.classList.toggle("has-two", has1 && has2);
    wrap.hidden = !(has1 || has2);
    return wrap;
  }

  function syncSolutionImage(doc, solBox, src) {
    if (!solBox) return false;
    var box = solBox.querySelector(".q-sol-image");
    if (!src) {
      if (box) box.hidden = true;
      return false;
    }
    if (!box) {
      box = doc.createElement("div");
      box.className = "q-sol-image";
      var img = doc.createElement("img");
      img.alt = "Çözüm görseli";
      box.appendChild(img);
      solBox.appendChild(box);
    }
    var targetImg = box.querySelector("img");
    if (targetImg && targetImg.getAttribute("src") !== src) {
      targetImg.setAttribute("src", src);
    }
    box.hidden = false;
    return true;
  }

  function applyTables(win, doc) {
    if (win && win.PePrintRender && win.PePrintRender.applyTables) {
      try {
        win.PePrintRender.applyTables(doc);
      } catch (err) {}
    }
  }

  function init() {
    var frame = document.querySelector("iframe.pe-q-print-frame");
    var stemEl = document.querySelector('textarea[name="stem"]');
    if (!frame || !stemEl) return;

    var stemBelowEl = document.querySelector('textarea[name="stem_below"]');
    var solutionEl = document.querySelector('textarea[name="solution"]');
    var correctEl = document.querySelector('select[name="correct_option"]');
    var imgPosEl = document.querySelector('select[name="stem_image_position"]');
    var tableModeEl = document.getElementById("pe-option-table-mode");
    var tableHdrWrap = document.getElementById("pe-table-headers");
    var tableHdrInputs = [1, 2, 3].map(function (n) {
      return document.querySelector('input[name="table_header_' + n + '"]');
    });
    var qImgPreview = document.querySelector('img.pe-q-preview[data-image-field="image"]');
    var qImg2Preview = document.querySelector('img.pe-q-preview[data-image-field="image_2"]');

    function toggleHeaderInputs() {
      if (!tableModeEl || !tableHdrWrap) return;
      var m = tableModeEl.value || "none";
      tableHdrWrap.hidden = m === "none";
      if (tableHdrInputs[2]) tableHdrInputs[2].hidden = m !== "triple";
    }
    toggleHeaderInputs();
    var solImgPreview = document.querySelector('img.pe-q-preview[data-image-field="solution_image"]');
    var optInputs = LETTERS.map(function (L) {
      return {
        letter: L,
        input: document.querySelector('input[name="option_' + L.toLowerCase() + '"]'),
      };
    });

    var timer = null;
    var retryCount = 0;

    function syncNow() {
      var win;
      var doc;
      try {
        win = frame.contentWindow;
        doc = frame.contentDocument || (win && win.document);
      } catch (err) {
        return;
      }
      if (!doc || !doc.body) return;
      var main = doc.querySelector(".q-main");
      if (!main) return;
      if (win.PeImageSide && win.PeImageSide.unwrap) win.PeImageSide.unwrap(main);

      if (
        (!win.PePrintRender || !win.PePrintRender.richBlocksHtml) &&
        (!win.KpssMathRender || !win.KpssMathRender.examDocumentHtml)
      ) {
        if (retryCount < 20) {
          retryCount += 1;
          window.setTimeout(syncNow, 120);
        }
        return;
      }
      retryCount = 0;

      var imgSrc = previewSrc(qImgPreview);
      var img2Src = previewSrc(qImg2Preview);
      var imgBox = syncStemImages(doc, imgSrc, img2Src);
      var hasAnyImg = !!(imgSrc || img2Src);
      var rawTop = stemEl.value || "";
      var rawBot = stemBelowEl ? stemBelowEl.value || "" : "";
      var pos = imgPosEl ? imgPosEl.value : "below";
      var showTop = rawTop;
      var showBot = rawBot;
      if (!rawBot.trim() && hasAnyImg && pos === "above") {
        showTop = "";
        showBot = rawTop;
      }
      var aboveNode = ensureStemSlot(doc, main, "q-stem-above", imgBox, true);
      var belowNode = ensureStemSlot(doc, main, "q-stem-below", imgBox || aboveNode, false);
      if (showTop.trim()) {
        aboveNode.hidden = false;
        setMathEl(win, aboveNode, showTop);
      } else {
        aboveNode.hidden = true;
        aboveNode.setAttribute("data-raw", "");
        aboveNode.innerHTML = "";
      }
      if (showBot.trim()) {
        belowNode.hidden = false;
        setMathEl(win, belowNode, showBot);
      } else {
        belowNode.hidden = true;
        belowNode.setAttribute("data-raw", "");
        belowNode.innerHTML = "";
      }
      var sideEl = document.querySelector('select[name="stem_image_side"]');
      var side = sideEl ? sideEl.value : main.getAttribute("data-image-side") || "center";
      if (win.PeImageSide && win.PeImageSide.apply) win.PeImageSide.apply(main, side);

      var optList = doc.querySelector(".q-options");
      if (optList) {
        optInputs.forEach(function (item) {
          if (!item.input) return;
          var val = item.input.value || "";
          var trimmed = val.trim();
          var preview = document.querySelector(
            'img.pe-q-preview[data-image-field="option_' + item.letter.toLowerCase() + '_image"]'
          );
          var src = preview && !preview.hidden && preview.getAttribute("src") ? preview.src : "";
          var li = findOptionItem(optList, item.letter);
          if (!trimmed && !src && item.letter !== "A") {
            if (li) li.hidden = true;
            return;
          }
          li = ensureOptionItem(doc, optList, item.letter);
          li.hidden = false;
          var img = li.querySelector("img");
          var textEl = li.querySelector(".opt-text");
          if (src) {
            if (!img) {
              img = doc.createElement("img");
              li.appendChild(img);
            }
            img.src = src;
            img.alt = item.letter;
            if (textEl) textEl.hidden = true;
          } else {
            if (img) img.remove();
            if (textEl) textEl.hidden = false;
            setMathEl(win, textEl, val);
          }
        });
      }

      var solBox = doc.querySelector(".q-sol-preview");
      if (solBox) {
        var solText = solutionEl ? solutionEl.value || "" : "";
        var hasSolImg = syncSolutionImage(doc, solBox, previewSrc(solImgPreview));
        var keyVal = correctEl ? (correctEl.value || "").trim() : "";
        if (win.PeSolutionCard) win.PeSolutionCard.setKey(solBox, keyVal);
        if (solText.trim() || hasSolImg) {
          solBox.hidden = false;
          setMathEl(win, solBox.querySelector(".q-sol-body"), solText);
        } else {
          solBox.hidden = true;
        }
      }

      var block = doc.querySelector(".q-block[data-table]");
      if (block && tableModeEl) {
        var modeVal = tableModeEl.value || "none";
        block.setAttribute("data-table", modeVal);
        var colN = modeVal === "dual" ? 2 : modeVal === "triple" ? 3 : 0;
        if (colN) {
          var hdrVals = tableHdrInputs
            .slice(0, colN)
            .map(function (inp) {
              return inp ? (inp.value || "").trim() : "";
            });
          block.setAttribute("data-table-headers", hdrVals.join("|"));
        } else {
          block.removeAttribute("data-table-headers");
        }
      }

      applyTables(win, doc);
      if (win.PePrintRender && win.PePrintRender.fitOptionRows) win.PePrintRender.fitOptionRows(doc);
    }

    function scheduleSync() {
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        timer = null;
        syncNow();
      }, 30);
    }

    var imgSideEl = document.querySelector('select[name="stem_image_side"]');
    window.addEventListener("message", function (ev) {
      if (ev.origin !== window.location.origin) return;
      var data = ev.data || {};
      if (data.type !== "pe-qimg-side" || !imgSideEl) return;
      imgSideEl.value = data.side === "left" || data.side === "right" ? data.side : "center";
    });
    [stemEl, stemBelowEl, solutionEl, correctEl, imgPosEl, imgSideEl, tableModeEl]
      .concat(tableHdrInputs)
      .forEach(function (el) {
        if (!el) return;
        el.addEventListener("input", scheduleSync);
        el.addEventListener("change", function () {
          toggleHeaderInputs();
          scheduleSync();
        });
      });
    optInputs.forEach(function (item) {
      if (!item.input) return;
      item.input.addEventListener("input", scheduleSync);
      item.input.addEventListener("change", scheduleSync);
    });

    if (window.MutationObserver) {
      [qImgPreview, qImg2Preview, solImgPreview].forEach(function (imgEl) {
        if (!imgEl) return;
        new MutationObserver(scheduleSync).observe(imgEl, {
          attributes: true,
          attributeFilter: ["src", "hidden"],
        });
      });
    }

    frame.addEventListener("load", syncNow);
    if (frame.contentDocument && frame.contentDocument.readyState === "complete") {
      syncNow();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
