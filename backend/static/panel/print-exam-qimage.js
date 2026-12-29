(function () {
  function sideOf(raw) {
    return raw === "left" || raw === "right" ? raw : "center";
  }

  function unwrapSide(main) {
    if (!main) return;
    var wrap = main.querySelector(":scope > .q-side");
    if (!wrap) return;
    while (wrap.firstChild) main.insertBefore(wrap.firstChild, wrap);
    wrap.remove();
  }

  function visibleStem(el) {
    if (!el || el.hidden) return false;
    return !!((el.getAttribute("data-raw") || el.textContent || "").trim());
  }

  function applyImageSide(main, side) {
    if (!main) return "center";
    unwrapSide(main);
    side = sideOf(side);
    main.setAttribute("data-image-side", side);
    var images = main.querySelector(".q-images");
    var above = main.querySelector(".q-stem-above");
    var below = main.querySelector(".q-stem-below");
    if (side === "center" || !images || images.hidden) return side;
    var beside = visibleStem(above) ? above : visibleStem(below) ? below : null;
    if (!beside) return side;
    var wrap = document.createElement("div");
    wrap.className = "q-side is-" + side;
    var anchor = beside.compareDocumentPosition(images) & Node.DOCUMENT_POSITION_FOLLOWING ? beside : images;
    main.insertBefore(wrap, anchor);
    if (side === "left") {
      wrap.appendChild(images);
      wrap.appendChild(beside);
    } else {
      wrap.appendChild(beside);
      wrap.appendChild(images);
    }
    return side;
  }

  window.PeImageSide = { apply: applyImageSide, unwrap: unwrapSide };

  var SHEET_W = 216;
  var SHEET_H = 303;
  var MIN_W_MM = 10;
  var MAX_W_MM = 100;
  var MIN_OFF_MM = -90;
  var MAX_OFF_MM = 90;

  var floatBootEl = document.getElementById("pe-float-bootstrap");
  var singleBootEl = document.getElementById("pe-qprint-bootstrap");
  var mode = floatBootEl ? "booklet" : singleBootEl ? "single" : "";
  if (!mode) return;
  document.querySelectorAll(".q-main[data-image-side]").forEach(function (main) {
    applyImageSide(main, main.getAttribute("data-image-side"));
  });

  var boot = {};
  try {
    boot = JSON.parse((floatBootEl || singleBootEl).textContent || "{}");
  } catch (err) {
    return;
  }
  var layoutUrl = boot.layoutUrl || "";
  var qImgTpl = boot.questionImageUrlTpl || "";
  var singleImgUrl = boot.questionImageUrl || "";
  var kind = boot.kind || "A";
  var csrf = boot.csrf || "";
  if (mode === "booklet" && !layoutUrl) return;
  if (mode === "single" && !singleImgUrl) return;

  var selected = null;
  var drag = null;
  var pending = Promise.resolve();

  function clamp(v, lo, hi) {
    return Math.min(Math.max(v, lo), hi);
  }

  function round2(v) {
    return Math.round(v * 100) / 100;
  }

  function urlFor(tpl, id) {
    return String(tpl || "").replace("/0/", "/" + id + "/");
  }

  function fieldOf(qimg) {
    var f = (qimg && qimg.getAttribute("data-image-field")) || "";
    if (!f && qimg) {
      var img = qimg.querySelector("img");
      f = (img && img.getAttribute("data-image-field")) || "";
    }
    return f === "image_2" ? "image_2" : "image";
  }

  function mmPerPx(container) {
    if (mode === "booklet" && container) {
      var r = container.getBoundingClientRect();
      return {
        x: SHEET_W / Math.max(r.width, 1),
        y: SHEET_H / Math.max(r.height, 1),
      };
    }
    // CSS px -> mm (1in = 96px = 25.4mm)
    var factor = 25.4 / 96;
    return { x: factor, y: factor };
  }

  function readBox(qimg) {
    return {
      w: parseFloat(qimg.getAttribute("data-img-w")) || 0,
      x: parseFloat(qimg.getAttribute("data-img-x")) || 0,
      y: parseFloat(qimg.getAttribute("data-img-y")) || 0,
    };
  }

  function applyBox(qimg, box) {
    var w = box.w > 0 ? round2(clamp(box.w, MIN_W_MM, MAX_W_MM)) : 0;
    var x = round2(clamp(box.x || 0, MIN_OFF_MM, MAX_OFF_MM));
    var y = round2(clamp(box.y || 0, MIN_OFF_MM, MAX_OFF_MM));
    qimg.setAttribute("data-img-w", String(w));
    qimg.setAttribute("data-img-x", String(x));
    qimg.setAttribute("data-img-y", String(y));
    if (w > 0) {
      qimg.style.setProperty("--q-img-w", w + "mm");
      qimg.classList.add("has-w");
    } else {
      qimg.style.removeProperty("--q-img-w");
      qimg.classList.remove("has-w");
    }
    qimg.style.setProperty("--q-img-x", x + "mm");
    qimg.style.setProperty("--q-img-y", y + "mm");
    qimg.classList.toggle("is-custom", !!(w || x || y));
    return { w: w, x: x, y: y };
  }

  function stemSlots(qimg) {
    var main = qimg.closest(".q-main");
    if (!main) return { above: null, below: null };
    return {
      above: main.querySelector(".q-stem-above"),
      below: main.querySelector(".q-stem-below"),
    };
  }

  function rawOf(el) {
    if (!el || el.hidden) return "";
    return (el.getAttribute("data-raw") || el.textContent || "").trim();
  }

  function setStemSlot(el, text) {
    if (!el) return;
    var val = (text || "").trim();
    el.setAttribute("data-raw", val);
    if (!val) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    el.hidden = false;
    if (window.PePrintRender && window.PePrintRender.richBlocksHtml) {
      el.innerHTML = window.PePrintRender.richBlocksHtml(val);
    } else if (window.KpssMathRender && window.KpssMathRender.examDocumentHtml) {
      el.innerHTML = window.KpssMathRender.examDocumentHtml(val);
    } else {
      el.textContent = val;
    }
  }

  function isAboveStem(qimg) {
    var slots = stemSlots(qimg);
    return !rawOf(slots.above) && !!rawOf(slots.below);
  }

  function updatePosLabel(qimg) {
    var btn = qimg.querySelector('.pe-qimg-bar button[data-act="toggle-pos"]');
    if (!btn) return;
    var slots = stemSlots(qimg);
    var both = !!rawOf(slots.above) && !!rawOf(slots.below);
    btn.hidden = both;
    btn.textContent = isAboveStem(qimg) ? "Alta al" : "Üste al";
  }

  function placeBar(qimg) {
    var frame = qimg.querySelector(".q-image-frame");
    if (!frame) return;
    var fr = frame.getBoundingClientRect();
    var sheet = qimg.closest(".sheet");
    var topDist = sheet ? fr.top - sheet.getBoundingClientRect().top : fr.top;
    qimg.classList.toggle("is-bar-below", topDist < 36);
  }

  function ensureChrome(qimg) {
    var frame = qimg.querySelector(".q-image-frame");
    if (!frame) return;
    if (frame.querySelector(".pe-qimg-ui")) {
      updatePosLabel(qimg);
      return;
    }
    var ui = document.createElement("div");
    ui.className = "pe-qimg-ui";

    var bar = document.createElement("div");
    bar.className = "pe-qimg-bar";
    var actions =
      mode === "booklet"
        ? [
            ["text", "Üst/Alt Metin"],
            ["toggle-pos", isAboveStem(qimg) ? "Alta al" : "Üste al"],
            ["side-left", "Sola"],
            ["side-center", "Ortaya"],
            ["side-right", "Sağa"],
            ["edit", "Düzenle"],
            ["reset", "Sıfırla"],
            ["delete", "Sil"],
          ]
        : [
            ["side-left", "Sola"],
            ["side-center", "Ortaya"],
            ["side-right", "Sağa"],
            ["reset", "Konumu Sıfırla"],
            ["delete", "Sil"],
          ];
    actions.forEach(function (pair) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.setAttribute("data-act", pair[0]);
      btn.textContent = pair[1];
      bar.appendChild(btn);
    });
    ui.appendChild(bar);

    ["nw", "ne", "e", "se", "sw", "w"].forEach(function (dir) {
      var h = document.createElement("span");
      h.className = "pe-qimg-h";
      h.setAttribute("data-dir", dir);
      ui.appendChild(h);
    });
    frame.appendChild(ui);
  }

  function clearSelect() {
    if (selected) selected.classList.remove("is-selected");
    selected = null;
  }

  function selectQimg(qimg) {
    if (selected && selected !== qimg) selected.classList.remove("is-selected");
    selected = qimg;
    if (qimg) {
      ensureChrome(qimg);
      qimg.classList.add("is-selected");
      placeBar(qimg);
      document.dispatchEvent(new CustomEvent("pe:clear-float"));
    }
  }

  function postLayout(payload) {
    pending = pending.then(function () {
      return fetch(layoutUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrf,
        },
        body: JSON.stringify(payload),
      })
        .then(function (res) {
          return res.json();
        })
        .catch(function () {
          return { ok: false };
        });
    });
    return pending;
  }

  function saveBox(qimg, reset) {
    var field = fieldOf(qimg);
    var box = readBox(qimg);
    if (mode === "single") {
      pending = pending.then(function () {
        var fd = new FormData();
        fd.append("field", field);
        fd.append("action", "layout");
        fd.append("w_mm", String(box.w));
        fd.append("x_mm", String(box.x));
        fd.append("y_mm", String(box.y));
        if (reset) fd.append("reset", "1");
        return fetch(singleImgUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: { "X-CSRFToken": csrf },
          body: fd,
        })
          .then(function (res) {
            return res.json();
          })
          .catch(function () {
            return { ok: false };
          });
      });
      return pending;
    }
    var block = qimg.closest(".q-block[data-public-id]");
    if (!block) return Promise.resolve();
    var pid = block.getAttribute("data-public-id");
    return postLayout({
      action: "image_box",
      booklet_kind: kind,
      public_id: pid,
      field: field,
      w_mm: box.w,
      x_mm: box.x,
      y_mm: box.y,
      reset: !!reset,
    }).then(function (data) {
      if (!data || !data.ok) return;
      window.dispatchEvent(new Event("beforeprint"));
    });
  }

  function togglePosition(qimg) {
    var block = qimg.closest(".q-block[data-public-id]");
    var slots = stemSlots(qimg);
    if (!block || !slots.above || !slots.below) return;
    var topRaw = rawOf(slots.above);
    var botRaw = rawOf(slots.below);
    if (topRaw && botRaw) return;
    var nextPos = isAboveStem(qimg) ? "below" : "above";
    var text = topRaw || botRaw;
    if (nextPos === "above") {
      setStemSlot(slots.above, "");
      setStemSlot(slots.below, text);
    } else {
      setStemSlot(slots.above, text);
      setStemSlot(slots.below, "");
    }
    updatePosLabel(qimg);
    var main = qimg.closest(".q-main");
    if (main) applyImageSide(main, main.getAttribute("data-image-side"));
    placeBar(qimg);
    postLayout({
      action: "image_pos",
      booklet_kind: kind,
      public_id: block.getAttribute("data-public-id"),
      position: nextPos,
    }).then(function () {
      window.dispatchEvent(new Event("beforeprint"));
    });
  }

  var textModal = null;
  var textTarget = null;

  function ensureTextModal() {
    if (textModal) return textModal;
    var wrap = document.createElement("div");
    wrap.className = "pe-qimg-modal";
    wrap.hidden = true;
    wrap.innerHTML =
      '<div class="pe-qimg-dialog" role="dialog" aria-modal="true">' +
      "<h3>Görsel üstü ve altı metin</h3>" +
      '<label>Görselin üstü (isteğe bağlı)<textarea rows="3" data-slot="above" placeholder="Örn: Aşağıdaki afişi inceleyiniz."></textarea></label>' +
      '<label>Görselin altı (isteğe bağlı)<textarea rows="3" data-slot="below" placeholder="Örn: **Afişin ana düşüncesi hangisidir?**"></textarea></label>' +
      '<p class="pe-qimg-dialog-hint">Kalın için **metin**, italik için *metin*, renk için {red}metin{/red} kullanabilirsiniz.</p>' +
      '<div class="pe-qimg-dialog-actions">' +
      '<button type="button" class="is-cancel">İptal</button>' +
      '<button type="button" class="is-save">Kaydet</button>' +
      "</div>" +
      "</div>";
    wrap.addEventListener("pointerdown", function (ev) {
      if (ev.target === wrap) closeTextModal();
    });
    wrap.querySelector(".is-cancel").addEventListener("click", closeTextModal);
    wrap.querySelector(".is-save").addEventListener("click", saveTextModal);
    document.body.appendChild(wrap);
    textModal = wrap;
    return wrap;
  }

  function closeTextModal() {
    if (textModal) textModal.hidden = true;
    textTarget = null;
  }

  function openTextModal(qimg) {
    var modal = ensureTextModal();
    var slots = stemSlots(qimg);
    textTarget = qimg;
    modal.querySelector('textarea[data-slot="above"]').value = rawOf(slots.above);
    modal.querySelector('textarea[data-slot="below"]').value = rawOf(slots.below);
    modal.hidden = false;
    modal.querySelector('textarea[data-slot="above"]').focus();
  }

  function saveTextModal() {
    if (!textModal || !textTarget) return;
    var qimg = textTarget;
    var block = qimg.closest(".q-block[data-public-id]");
    if (!block) return;
    var topVal = textModal.querySelector('textarea[data-slot="above"]').value.trim();
    var botVal = textModal.querySelector('textarea[data-slot="below"]').value.trim();
    if (!topVal && !botVal) {
      window.alert("Görselin üstüne veya altına en az bir metin yazın.");
      return;
    }
    postLayout({
      action: "image_text",
      booklet_kind: kind,
      public_id: block.getAttribute("data-public-id"),
      stem: topVal,
      stem_below: botVal,
    }).then(function (data) {
      if (!data || !data.ok) {
        window.alert((data && data.error) || "Metin kaydedilemedi.");
        return;
      }
      var slots = stemSlots(qimg);
      setStemSlot(slots.above, data.stem || "");
      setStemSlot(slots.below, data.stem_below || "");
      updatePosLabel(qimg);
      var main = qimg.closest(".q-main");
      if (main) applyImageSide(main, main.getAttribute("data-image-side"));
      placeBar(qimg);
      closeTextModal();
      window.dispatchEvent(new Event("beforeprint"));
    });
  }

  function setSide(qimg, side) {
    var main = qimg.closest(".q-main");
    if (!main) return;
    side = applyImageSide(main, side);
    placeBar(qimg);
    if (mode === "single") {
      var fd = new FormData();
      fd.append("field", fieldOf(qimg));
      fd.append("action", "side");
      fd.append("side", side);
      fetch(singleImgUrl, {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRFToken": csrf },
        body: fd,
      }).catch(function () {});
      if (window.parent && window.parent !== window) {
        window.parent.postMessage({ type: "pe-qimg-side", side: side }, window.location.origin);
      }
      window.dispatchEvent(new Event("beforeprint"));
      return;
    }
    var block = qimg.closest(".q-block[data-public-id]");
    if (!block) return;
    postLayout({
      action: "image_side",
      booklet_kind: kind,
      public_id: block.getAttribute("data-public-id"),
      side: side,
    }).then(function () {
      window.dispatchEvent(new Event("beforeprint"));
    });
  }

  function resetBox(qimg) {
    applyBox(qimg, { w: 0, x: 0, y: 0 });
    placeBar(qimg);
    saveBox(qimg, true);
  }

  function openEditor(qimg) {
    var img = qimg.querySelector("img");
    if (!img || !window.PeImageEdit) return;
    var qid = img.getAttribute("data-question-id") || "";
    var field = fieldOf(qimg);
    window.PeImageEdit.open({
      src: img.src,
      imgEl: img,
      imageField: field,
      questionSaveUrl: qid && qImgTpl ? urlFor(qImgTpl, qid) : "",
    });
  }

  function refreshImagesWrap(wrap) {
    if (!wrap) return;
    var visible = Array.prototype.filter.call(
      wrap.querySelectorAll(".q-image"),
      function (el) {
        return !el.hidden;
      }
    );
    wrap.classList.toggle("has-two", visible.length >= 2);
    if (visible.length === 0) wrap.hidden = true;
  }

  function deleteImage(qimg) {
    var img = qimg.querySelector("img");
    if (!img) return;
    var field = fieldOf(qimg);
    var url = "";
    if (mode === "single") {
      url = singleImgUrl;
    } else {
      var qid = img.getAttribute("data-question-id") || "";
      url = qid && qImgTpl ? urlFor(qImgTpl, qid) : "";
    }
    if (!url) return;
    if (!window.confirm("Bu soru görseli sorudan tamamen silinsin mi?")) return;
    var fd = new FormData();
    fd.append("field", field);
    fd.append("clear", "1");
    fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrf },
      body: fd,
    })
      .then(function (res) {
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          window.alert((data && data.error) || "Soru görseli silinemedi.");
          return;
        }
        var block = qimg.closest(".q-block[data-public-id]");
        var pid = block ? block.getAttribute("data-public-id") : "";
        var wrap = qimg.closest(".q-images");
        if (selected === qimg) selected = null;
        qimg.remove();
        refreshImagesWrap(wrap);
        if (mode === "booklet" && pid) {
          postLayout({
            action: "image_box",
            booklet_kind: kind,
            public_id: pid,
            field: field,
            reset: true,
          });
        } else if (mode === "single" && window.parent && window.parent !== window) {
          window.parent.postMessage(
            { type: "pe-qimg-deleted", field: field },
            window.location.origin
          );
        }
        window.dispatchEvent(new Event("beforeprint"));
      })
      .catch(function () {
        window.alert("Soru görseli silinemedi.");
      });
  }

  document.addEventListener("pe:clear-qimage", clearSelect);

  document.addEventListener("pointerdown", function (ev) {
    var barBtn = ev.target.closest(".pe-qimg-bar button");
    var qimg = ev.target.closest(".q-sheet .q-image, body.q-print-one .q-image");
    if (barBtn && qimg) {
      ev.preventDefault();
      ev.stopPropagation();
      var act = barBtn.getAttribute("data-act");
      if (act === "text") openTextModal(qimg);
      else if (act === "toggle-pos") togglePosition(qimg);
      else if (act === "side-left") setSide(qimg, "left");
      else if (act === "side-center") setSide(qimg, "center");
      else if (act === "side-right") setSide(qimg, "right");
      else if (act === "edit") openEditor(qimg);
      else if (act === "reset") resetBox(qimg);
      else if (act === "delete") deleteImage(qimg);
      return;
    }
    if (!qimg) {
      if (!ev.target.closest(".pe-edit-modal") && !ev.target.closest(".pe-qimg-modal")) clearSelect();
      return;
    }
    var frame = qimg.querySelector(".q-image-frame");
    var sheet = qimg.closest(".sheet");
    if (!frame || (mode === "booklet" && !sheet)) return;
    var handle = ev.target.closest(".pe-qimg-h");
    if (!handle && !ev.target.closest(".q-image-frame")) {
      clearSelect();
      return;
    }
    ev.preventDefault();
    ev.stopPropagation();
    selectQimg(qimg);

    var scale = mmPerPx(sheet);
    var fr = frame.getBoundingClientRect();
    var start = readBox(qimg);
    var startW = start.w > 0 ? start.w : round2(fr.width * scale.x);
    drag = {
      el: qimg,
      frame: frame,
      dir: handle ? handle.getAttribute("data-dir") : "",
      startX: ev.clientX,
      startY: ev.clientY,
      box: { w: startW, x: start.x, y: start.y },
      hadCustomW: start.w > 0,
      moved: false,
      scale: scale,
    };
    if (frame.setPointerCapture) {
      try {
        frame.setPointerCapture(ev.pointerId);
      } catch (err) {}
    }
  });

  document.addEventListener("pointermove", function (ev) {
    if (!drag) return;
    var dxPx = ev.clientX - drag.startX;
    var dyPx = ev.clientY - drag.startY;
    if (!drag.moved && Math.abs(dxPx) + Math.abs(dyPx) < 3) return;
    drag.moved = true;
    var dx = dxPx * drag.scale.x;
    var dy = dyPx * drag.scale.y;
    var b = drag.box;
    if (!drag.dir) {
      applyBox(drag.el, {
        w: drag.hadCustomW ? b.w : 0,
        x: b.x + dx,
        y: b.y + dy,
      });
    } else {
      var dir = drag.dir;
      var nextW = b.w;
      var nextX = b.x;
      if (dir.indexOf("e") >= 0) {
        nextW = b.w + dx;
      } else if (dir.indexOf("w") >= 0) {
        nextW = b.w - dx;
        var clampedW = clamp(nextW, MIN_W_MM, MAX_W_MM);
        nextX = b.x + (b.w - clampedW);
        nextW = clampedW;
      }
      applyBox(drag.el, { w: nextW, x: nextX, y: b.y });
    }
    placeBar(drag.el);
  });

  document.addEventListener("pointerup", function () {
    if (!drag) return;
    var el = drag.el;
    var moved = drag.moved;
    drag = null;
    if (moved) saveBox(el, false);
  });

  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && textModal && !textModal.hidden) {
      closeTextModal();
      return;
    }
    if (textModal && !textModal.hidden) return;
    if (!selected) return;
    if (ev.key !== "Delete" && ev.key !== "Backspace") return;
    var tag = (ev.target && ev.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (ev.target && ev.target.isContentEditable) return;
    ev.preventDefault();
    deleteImage(selected);
  });

  window.peQImageFlush = function () {
    return pending;
  };
})();
