/* İki bağımsız dikey sütunda gerçek yüksekliğe göre soru yerleştirme; aynı dersin sayfaları boşluksuz akar. */
(function () {
  function allQuestionSheets() {
    return Array.prototype.slice.call(document.querySelectorAll(".sheet.q-sheet"));
  }

  function blocksOf(sheet) {
    return Array.prototype.slice.call(sheet.querySelectorAll(".q-block"));
  }

  function bannerOf(sheet) {
    var el = sheet.querySelector(".q-sheet-badge, .q-sheet-ribbon");
    return el ? el.textContent.trim() : "";
  }

  function ensureFlowColumns(sheet) {
    var cols = sheet.querySelector(".booklet-cols");
    if (!cols) return null;
    cols.classList.add("is-flow");
    cols.classList.remove("is-wide");
    var copyline = cols.querySelector(".q-sheet-copyline");
    var left = cols.querySelector(".booklet-col-left");
    var right = cols.querySelector(".booklet-col-right");
    if (!left) {
      left = document.createElement("div");
      left.className = "booklet-col booklet-col-left";
    }
    if (!right) {
      right = document.createElement("div");
      right.className = "booklet-col booklet-col-right";
    }
    left.style.rowGap = "";
    right.style.rowGap = "";
    left.replaceChildren();
    right.replaceChildren();
    cols.replaceChildren();
    if (copyline) cols.appendChild(copyline);
    cols.appendChild(left);
    cols.appendChild(right);
    return { cols: cols, left: left, right: right };
  }

  function setContinuationHeader(sheet, banner) {
    var head = sheet.querySelector(".q-sheet-head");
    if (!head) return;
    head.classList.remove("is-start");
    head.classList.add("is-cont");
    var mast = head.querySelector(".q-sheet-mast");
    if (!mast) {
      mast = document.createElement("div");
      mast.className = "q-sheet-mast";
      head.appendChild(mast);
    }
    mast.innerHTML = "";
    var ruleLeft = document.createElement("span");
    ruleLeft.className = "q-sheet-rule";
    ruleLeft.setAttribute("aria-hidden", "true");
    var ribbon = document.createElement("span");
    ribbon.className = "q-sheet-ribbon";
    ribbon.textContent = banner || "DENEME SINAVI";
    var ruleRight = document.createElement("span");
    ruleRight.className = "q-sheet-rule";
    ruleRight.setAttribute("aria-hidden", "true");
    mast.appendChild(ruleLeft);
    mast.appendChild(ribbon);
    mast.appendChild(ruleRight);
  }

  function makeContinuationSheet(baseSheet, banner, idx) {
    var next = baseSheet.cloneNode(true);
    next.querySelectorAll(".q-block, .pe-float, .q-sheet-done").forEach(function (el) {
      el.remove();
    });
    setContinuationHeader(next, banner);
    var key = baseSheet.getAttribute("data-float-page") || "q";
    next.setAttribute("data-float-page", key + "-devam-" + idx);
    next.setAttribute("data-generated-cont", "1");
    return next;
  }

  function colLimit(cols) {
    return Math.max(100, cols.clientHeight);
  }

  function colOverflows(col, limit) {
    if (col.scrollHeight > col.clientHeight + 1) return true;
    var last = col.lastElementChild;
    if (!last) return false;
    var colRect = col.getBoundingClientRect();
    var lastRect = last.getBoundingClientRect();
    return lastRect.bottom > colRect.top + limit - 1;
  }

  function fitAlone(block, col, limit) {
    var scale = 1;
    block.style.zoom = "1";
    while (scale > 0.5 && colOverflows(col, limit)) {
      scale = Math.round((scale - 0.05) * 100) / 100;
      block.style.zoom = String(scale);
    }
  }

  function groupBySubject(sheets) {
    var groups = [];
    sheets.forEach(function (sheet) {
      var banner = bannerOf(sheet);
      var isStart = !!sheet.querySelector(".q-sheet-head.is-start");
      var last = groups[groups.length - 1];
      if (!last || isStart || last.banner !== banner) {
        groups.push({ banner: banner, sheets: [sheet] });
      } else {
        last.sheets.push(sheet);
      }
    });
    return groups;
  }

  function packGroup(group) {
    var sheets = group.sheets;
    if (!sheets.length) return;
    var blocks = [];
    sheets.forEach(function (s) {
      blocksOf(s).forEach(function (b) {
        b.style.zoom = "1";
        blocks.push(b);
      });
    });
    if (!blocks.length) return;

    var baseSheet = sheets[0];
    var usedSheets = [baseSheet];
    var pool = sheets.slice(1);
    var genIdx = 0;

    function openNextSheet(afterSheet) {
      var next = pool.length ? pool.shift() : null;
      if (!next) {
        genIdx += 1;
        next = makeContinuationSheet(baseSheet, group.banner, genIdx);
        afterSheet.after(next);
      } else {
        if (afterSheet.nextElementSibling !== next) {
          afterSheet.after(next);
        }
        setContinuationHeader(next, group.banner);
      }
      usedSheets.push(next);
      return next;
    }

    var curSheet = baseSheet;
    var pair = ensureFlowColumns(curSheet);
    var colIdx = 0; // 0 = left, 1 = right, 2 = sayfa dolu
    var oversize = window.PeOversize;

    function nextSheet() {
      curSheet = openNextSheet(curSheet);
      pair = ensureFlowColumns(curSheet);
      colIdx = 0;
    }

    blocks.forEach(function (block) {
      if (colIdx === 2) nextSheet();
      while (true) {
        var col = colIdx === 0 ? pair.left : pair.right;
        var limit = colLimit(pair.cols);
        col.appendChild(block);
        if (!colOverflows(col, limit)) {
          break;
        }
        if (col.children.length === 1) {
          if (!oversize) {
            fitAlone(block, col, limit);
            break;
          }
          // Tam genişlik için boş sayfa gerekir.
          if (colIdx === 1) {
            col.removeChild(block);
            nextSheet();
            continue;
          }
          oversize.fit(block, pair.cols, col);
          colIdx = 2;
          break;
        }
        col.removeChild(block);
        if (colIdx === 0) {
          colIdx = 1;
        } else {
          nextSheet();
        }
      }
    });

    // Artık soru kalmayan fazla sayfaları kaldır.
    pool.forEach(function (unused) {
      if (!unused.querySelector(".pe-float")) {
        unused.remove();
      }
    });
  }

  function updateSummaryCount() {
    var sheets = document.querySelectorAll(".sheet").length;
    var bar = document.querySelector(".screen-bar span");
    if (bar && /\d+\s+sayfa/.test(bar.textContent)) {
      bar.textContent = bar.textContent.replace(/\d+\s+sayfa/, sheets + " sayfa");
    }
  }

  function renumber(doneEl) {
    var sheets = allQuestionSheets();
    if (!sheets.length) return;
    var start = 2;
    var first = sheets[0] && sheets[0].querySelector(".q-sheet-pg");
    if (first && first.textContent.trim()) {
      start = parseInt(first.textContent, 10) || 2;
    }
    sheets.forEach(function (sheet, i) {
      var pg = sheet.querySelector(".q-sheet-pg");
      if (pg) pg.textContent = String(start + i);
      var nextTxt = sheet.querySelector(".q-sheet-next");
      if (nextTxt) {
        nextTxt.textContent = i === sheets.length - 1 ? "" : "Diğer Sayfaya Geçiniz";
      }
    });
    if (doneEl) {
      var last = sheets[sheets.length - 1];
      var foot = last.querySelector(".q-sheet-foot");
      if (foot) last.insertBefore(doneEl, foot);
      else last.appendChild(doneEl);

      // "TEST BİTTİ" satırı son kolonu taşırırsa önce boş sağ kolona, o da taşarsa yeni sayfaya al.
      var cols = last.querySelector(".booklet-cols");
      var right = last.querySelector(".booklet-col-right");
      var left = last.querySelector(".booklet-col-left");
      if (cols && left && window.PeOversize && cols.classList.contains("is-wide")) {
        window.PeOversize.refit(cols, left);
      } else if (cols && left && right) {
        var limit = colLimit(cols);
        var spilled = window.PeLastPage ? window.PeLastPage.settle(left, right, limit, colOverflows) : [];
        if (spilled.length) {
          var cont = makeContinuationSheet(last, bannerOf(last), 99 + sheets.length);
          last.after(cont);
          var nextPair = ensureFlowColumns(cont);
          var target = nextPair.left;
          spilled.forEach(function (block) {
            target.appendChild(block);
            if (target === nextPair.left && target.children.length > 1 &&
                colOverflows(target, colLimit(nextPair.cols))) {
              target = nextPair.right;
              target.appendChild(block);
            }
          });
          renumber(doneEl);
          return;
        }
      }
    }
    updateSummaryCount();
  }

  function balanceColumnSpacing(groups) {
    groups.forEach(function (group) {
      var activeCols = [];
      group.sheets.forEach(function (sheet) {
        if (!document.body.contains(sheet)) return;
        var cols = sheet.querySelector(".booklet-cols");
        if (!cols) return;
        var limit = colLimit(cols);
        [
          cols.querySelector(".booklet-col-left"),
          cols.querySelector(".booklet-col-right"),
        ].forEach(function (col) {
          if (col && col.children.length) {
            activeCols.push({ col: col, limit: limit });
          }
        });
      });

      activeCols.forEach(function (entry, idx) {
        var col = entry.col;
        var limit = entry.limit;
        col.style.rowGap = "";
        var items = Array.prototype.slice.call(col.children);
        var n = items.length;
        if (n < 2) return;
        var baseGap = parseFloat(window.getComputedStyle(col).rowGap) || 22.68;
        var used = 0;
        items.forEach(function (el) {
          used += el.getBoundingClientRect().height;
        });
        var spare = limit - used;
        if (spare <= baseGap * (n - 1) + 2) return;
        var isFull = idx < activeCols.length - 1;
        var targetGap = spare / n;
        var maxGap = isFull
          ? Math.min(limit * 0.24, 240)
          : Math.min(limit * 0.1, 80);
        var safeMax = Math.floor((limit - used - 4) / (n - 1));
        var finalGap = Math.max(baseGap, Math.min(targetGap, maxGap, safeMax));
        if (finalGap <= baseGap + 0.5) return;
        col.style.rowGap = Math.round(finalGap * 10) / 10 + "px";
        if (colOverflows(col, limit)) {
          col.style.rowGap = "";
        }
      });
    });
  }

  function run() {
    var sheets = allQuestionSheets();
    if (!sheets.length) return;
    if (window.PeOversize) window.PeOversize.resetAll();
    if (window.PePrintRender && window.PePrintRender.fitOptionRows) {
      window.PePrintRender.fitOptionRows();
    }
    var doneEl = document.querySelector(".sheet.q-sheet .q-sheet-done");
    if (doneEl && doneEl.parentNode) doneEl.parentNode.removeChild(doneEl);

    groupBySubject(sheets).forEach(packGroup);
    renumber(doneEl);
    balanceColumnSpacing(groupBySubject(allQuestionSheets()));
    window.dispatchEvent(new Event("resize"));
  }

  function whenReady(fn) {
    var imgs = Array.prototype.slice.call(document.querySelectorAll(".q-sheet img"));
    var left = imgs.length;
    var done = false;
    function fire() {
      if (done) return;
      done = true;
      fn();
    }
    if (!left) {
      fire();
      return;
    }
    imgs.forEach(function (img) {
      if (img.complete) {
        left -= 1;
        if (!left) fire();
        return;
      }
      img.addEventListener("load", function () {
        left -= 1;
        if (!left) fire();
      });
      img.addEventListener("error", function () {
        left -= 1;
        if (!left) fire();
      });
    });
    window.setTimeout(fire, 1200);
  }

  function readBoot() {
    var el = document.getElementById("pe-float-bootstrap");
    if (!el) return {};
    try {
      return JSON.parse(el.textContent || "{}");
    } catch (err) {
      return {};
    }
  }

  function syncParentIds(ids) {
    if (!ids || !window.parent || window.parent === window) return;
    try {
      var ta = window.parent.document.getElementById("print-exam-ids");
      if (window.parent.peSyncIds) window.parent.peSyncIds(ids);
      else if (ta) ta.value = ids.join("\n");
    } catch (err) {}
  }

  function measureForPack() {
    var sheets = allQuestionSheets();
    if (!sheets.length) return null;
    var heights = {};
    var colHeight = 0;
    var baseGap = 22.68;
    var doneEl = document.querySelector(".sheet.q-sheet .q-sheet-done");
    var doneReserve = doneEl ? Math.ceil(doneEl.getBoundingClientRect().height) + 4 : 0;
    sheets.forEach(function (sheet) {
      var cols = sheet.querySelector(".booklet-cols");
      if (cols) {
        var h = colLimit(cols);
        if (doneReserve && !sheet.querySelector(".q-sheet-done")) {
          h = Math.max(100, h - doneReserve);
        }
        if (!colHeight || h < colHeight) colHeight = h;
        var left = cols.querySelector(".booklet-col-left");
        if (left) {
          var prev = left.style.rowGap;
          left.style.rowGap = "";
          var g = parseFloat(window.getComputedStyle(left).rowGap);
          if (g > 0) baseGap = g;
          left.style.rowGap = prev;
        }
      }
      blocksOf(sheet).forEach(function (block) {
        var pid = block.getAttribute("data-public-id");
        if (!pid) return;
        var h = block.getBoundingClientRect().height;
        // Tam sayfa kaplayan sorunun yanına başka soru konmasın.
        if (window.PeOversize && window.PeOversize.isWide(block) && cols) {
          h = Math.max(h, colLimit(cols) * 2);
        }
        if (h > 0) heights[pid] = Math.round(h * 10) / 10;
      });
    });
    if (!colHeight || !Object.keys(heights).length) return null;
    return { heights: heights, col_height: colHeight, gap: baseGap };
  }

  var autoPackTried = false;

  function requestAutoPack(manual, triggerBtn) {
    var boot = readBoot();
    if (!boot.layoutUrl || !boot.csrf) return;
    if (!manual) {
      if (autoPackTried) return;
      if (!boot.autoPack || !boot.currentSig || boot.currentSig === boot.packedSig) return;
      var guardKey =
        "pe_autopack_" + boot.examId + "_" + (boot.kind || "A") + "_" + boot.currentSig;
      try {
        if (window.sessionStorage && window.sessionStorage.getItem(guardKey)) return;
        if (window.sessionStorage) window.sessionStorage.setItem(guardKey, "1");
      } catch (err) {}
      autoPackTried = true;
    }
    var payload = measureForPack();
    if (!payload) return;
    payload.action = "auto_pack";
    payload.booklet_kind = boot.kind || "A";
    var prevLabel = triggerBtn ? triggerBtn.textContent : "";
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.textContent = "Sıralanıyor…";
    }
    var request = fetch(boot.layoutUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": boot.csrf,
      },
      body: JSON.stringify(payload),
    })
      .then(function (res) {
        return res.json();
      });
    if (window.PePrintReady) {
      request = window.PePrintReady.track(request, function (d) { return !!(d && d.ok && d.changed); });
    }
    request
      .then(function (data) {
        if (!data || !data.ok) {
          if (triggerBtn) {
            triggerBtn.disabled = false;
            triggerBtn.textContent = prevLabel;
          }
          return;
        }
        if (data.changed) {
          syncParentIds(data.a_ids);
          window.location.reload();
          return;
        }
        if (triggerBtn) {
          triggerBtn.textContent = "Zaten en az sayfada ✓";
          window.setTimeout(function () {
            triggerBtn.disabled = false;
            triggerBtn.textContent = prevLabel;
          }, 2000);
        }
      })
      .catch(function () {
        if (triggerBtn) {
          triggerBtn.disabled = false;
          triggerBtn.textContent = prevLabel;
        }
      });
  }

  function boot() {
    var packBtn = document.getElementById("pe-auto-pack");
    if (packBtn) {
      packBtn.addEventListener("click", function () {
        requestAutoPack(true, packBtn);
      });
    }
    var gate = window.PePrintReady;
    var release = gate ? gate.hold() : function () {};
    whenReady(function () {
      try {
        run();
      } catch (err) {
        release();
        throw err;
      }
      var images = gate ? gate.imagesLoaded(10000) : Promise.resolve(false);
      images
        .then(function (waited) {
          if (waited) run();
          return document.fonts && document.fonts.ready;
        })
        .then(function () {
          if (document.fonts && document.fonts.ready) run();
          requestAutoPack(false, null);
        })
        .finally(release);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
  window.addEventListener("beforeprint", run);
})();
