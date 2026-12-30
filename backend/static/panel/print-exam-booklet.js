(function () {
  function richBlocksHtml(raw, renderer) {
    var render = renderer || (window.KpssMathRender && window.KpssMathRender.examDocumentHtml);
    if (!render) return null;
    var src = String(raw || "")
      .replace(/\s*<!--optcols:[^>]*-->\s*/g, "\n")
      .replace(/\r\n?/g, "\n");
    if (!src.trim()) return "";
    var lines = src.split("\n");
    var parts = [];
    var buf = [];
    function flush() {
      if (!buf.length) return;
      var chunk = buf.join("\n");
      buf = [];
      var html = render(chunk);
      if (html) parts.push(html);
    }
    for (var i = 0; i < lines.length; i++) {
      if (lines[i].trim() === "") {
        flush();
        if (parts.length) {
          parts.push('<div class="pe-blank-line" aria-hidden="true"></div>');
        }
      } else {
        buf.push(lines[i]);
      }
    }
    flush();
    while (
      parts.length &&
      parts[parts.length - 1].indexOf("pe-blank-line") !== -1
    ) {
      parts.pop();
    }
    return parts.join("");
  }

  function optionBlocksHtml(raw) {
    var R = window.KpssMathRender;
    if (!R || !window.PeOptionRender) return richBlocksHtml(raw);
    return richBlocksHtml(raw, function (chunk) {
      return window.PeOptionRender.html(chunk, R);
    });
  }

  window.PePrintRender = {
    richBlocksHtml: richBlocksHtml,
    optionBlocksHtml: optionBlocksHtml,
  };

  function renderNode(el) {
    if (!el || !window.KpssMathRender) return;
    var raw = el.getAttribute("data-raw") || el.textContent || "";
    var html = el.classList.contains("opt-text") ? optionBlocksHtml(raw) : richBlocksHtml(raw);
    if (html !== null) {
      el.innerHTML = html;
    }
  }

  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function inlineHtml(text) {
    if (window.KpssMathRender && window.KpssMathRender.plainInline) {
      return window.KpssMathRender.plainInline(text);
    }
    return escapeHtml(text);
  }

  function applyTables(root) {
    var scope = root || document;
    var OT = window.KpssOptionTable;
    scope.querySelectorAll(".q-block[data-table]").forEach(function (block) {
      var mode = (block.getAttribute("data-table") || "none").trim();
      var ul = block.querySelector(".q-options");
      if (!ul) return;
      var prevTbl = block.querySelector(".q-opt-table");
      if (prevTbl) prevTbl.remove();
      ul.hidden = false;
      var colN = mode === "dual" ? 2 : mode === "triple" ? 3 : 0;
      if (!colN || !OT || !OT.cellsOf) return;

      var lis = Array.prototype.slice.call(ul.querySelectorAll("li")).filter(function (li) {
        return !li.hidden;
      });
      var rows = [];
      var texts = [];
      lis.forEach(function (li) {
        var letEl = li.querySelector(".let");
        var txtEl = li.querySelector(".opt-text");
        var raw = txtEl ? txtEl.getAttribute("data-raw") || txtEl.textContent || "" : "";
        var cells = OT.cellsOf(raw);
        texts.push(raw);
        rows.push({
          letter: letEl ? letEl.textContent.trim() : "",
          raw: raw,
          cells: cells && cells.length === colN ? cells : null,
        });
      });
      var validCount = rows.filter(function (r) {
        return !!r.cells;
      }).length;
      if (validCount < 2) return;

      var stemRaw = "";
      block.querySelectorAll(".q-stem").forEach(function (s) {
        var r = s.getAttribute("data-raw") || "";
        if (r) stemRaw += (stemRaw ? "\n" : "") + r;
      });
      var customHdrs = (block.getAttribute("data-table-headers") || "")
        .split("|")
        .map(function (h) {
          return h.trim();
        });
      var headers =
        customHdrs.length === colN && customHdrs.some(Boolean)
          ? customHdrs
          : OT.headersFor
          ? OT.headersFor(stemRaw, texts, colN) || []
          : [];

      var tbl = document.createElement("table");
      tbl.className = "q-opt-table is-cols-" + colN;
      if (headers.length === colN && headers.some(Boolean)) {
        var thead = document.createElement("thead");
        var htr = document.createElement("tr");
        var corner = document.createElement("th");
        corner.className = "q-opt-corner";
        corner.setAttribute("aria-hidden", "true");
        htr.appendChild(corner);
        headers.forEach(function (h) {
          var th = document.createElement("th");
          th.innerHTML = inlineHtml(h);
          htr.appendChild(th);
        });
        thead.appendChild(htr);
        tbl.appendChild(thead);
      }

      var tbody = document.createElement("tbody");
      rows.forEach(function (r) {
        var tr = document.createElement("tr");
        var tdLet = document.createElement("td");
        tdLet.className = "q-opt-let";
        tdLet.textContent = r.letter;
        tr.appendChild(tdLet);
        if (r.cells) {
          r.cells.forEach(function (cell) {
            var td = document.createElement("td");
            td.innerHTML = inlineHtml(cell);
            tr.appendChild(td);
          });
        } else {
          var tdSpan = document.createElement("td");
          tdSpan.colSpan = colN;
          tdSpan.innerHTML = inlineHtml(r.raw);
          tr.appendChild(tdSpan);
        }
        tbody.appendChild(tr);
      });
      tbl.appendChild(tbody);
      ul.hidden = true;
      ul.after(tbl);
    });
  }

  window.PePrintRender.applyTables = applyTables;

  function optionBlockOverflows(ul) {
    var box = ul.parentElement || ul;
    if (ul.scrollWidth > ul.clientWidth + 1) return true;
    var boxRect = box.getBoundingClientRect();
    var items = ul.querySelectorAll("li");
    for (var i = 0; i < items.length; i++) {
      var rect = items[i].getBoundingClientRect();
      if (rect.width < 1) continue;
      if (rect.right > boxRect.right + 1 || rect.left < boxRect.left - 1) return true;
    }
    return false;
  }

  // Tek satır düzende şıklar sığmayıp ikinci satıra kayıyorsa true döner.
  function rowOptionsWrap(ul) {
    var items = ul.querySelectorAll(":scope > li:not([hidden])");
    var first = null;
    for (var i = 0; i < items.length; i++) {
      var rect = items[i].getBoundingClientRect();
      if (rect.width < 1) continue;
      if (!first) {
        first = rect;
      } else if (rect.top >= first.bottom - 1) {
        return true;
      }
    }
    return false;
  }

  // 2×2 düzende bir şık alt satıra kayıyorsa true döner.
  function gridOptionWraps(ul) {
    var texts = ul.querySelectorAll("li:not([hidden]) .opt-text:not([hidden])");
    for (var i = 0; i < texts.length; i++) {
      var el = texts[i];
      var height = el.getBoundingClientRect().height;
      if (height < 1) continue;
      var prev = el.style.whiteSpace;
      el.style.whiteSpace = "nowrap";
      var oneLine = el.getBoundingClientRect().height;
      el.style.whiteSpace = prev;
      if (height > oneLine + 4) return true;
    }
    return false;
  }

  // Tek satırda şık arası boşluk en fazla 8 mm; yer darsa 2 mm'ye kadar iner.
  function spaceRowOptions(ul) {
    var items = ul.querySelectorAll(":scope > li:not([hidden])");
    if (items.length < 2 || !ul.clientWidth) return;
    var used = 0;
    for (var i = 0; i < items.length; i++) used += items[i].getBoundingClientRect().width;
    var pxPerMm = 96 / 25.4;
    var free = (ul.clientWidth - used - 1) / (items.length - 1);
    var gap = Math.max(2 * pxPerMm, Math.min(8 * pxPerMm, free));
    ul.style.columnGap = Math.floor(gap * 10) / 10 + "px";
  }

  function fitOptionRows(root) {
    var scope = root || document;
    scope.querySelectorAll(".q-options[data-fit-from]").forEach(function (ul) {
      if (ul.hidden) return;
      ul.style.columnGap = "";
      ul.classList.remove("is-grid", "is-stack");
      ul.classList.add(ul.getAttribute("data-fit-from"));
    });
    scope.querySelectorAll(".q-options.is-row, .q-options.is-grid").forEach(function (ul) {
      if (ul.hidden) return;
      ul.setAttribute("data-fit-from", ul.classList.contains("is-row") ? "is-row" : "is-grid");
      if (ul.classList.contains("is-row") && (optionBlockOverflows(ul) || rowOptionsWrap(ul))) {
        ul.classList.remove("is-row");
        ul.classList.add("is-grid");
      } else if (ul.classList.contains("is-row")) {
        spaceRowOptions(ul);
      }
      if (ul.classList.contains("is-grid") && (optionBlockOverflows(ul) || gridOptionWraps(ul))) {
        ul.classList.remove("is-grid");
        ul.classList.add("is-stack");
      }
    });
  }

  window.PePrintRender.fitOptionRows = fitOptionRows;

  function go() {
    document.querySelectorAll("[data-math]").forEach(renderNode);
    applyTables();
    fitOptionRows();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", go);
  } else {
    go();
  }

  var btn = document.getElementById("print-booklet");
  if (btn) {
    btn.addEventListener("click", function () {
      go();
      var flush = Promise.all([
        window.peFloatFlush ? window.peFloatFlush() : Promise.resolve(),
        window.peQImageFlush ? window.peQImageFlush() : Promise.resolve(),
      ]);
      flush.finally(function () {
        if (window.PePrintReady && window.PePrintReady.isBusy()) return;
        window.print();
      });
    });
  }
})();
