/* Soru bloğu sayfaya sığmazsa bütün soru sonraki yaprağa geçer. */
(function () {
  function blocksOf(sheet) {
    return Array.prototype.slice.call(sheet.querySelectorAll(".q-block"));
  }

  function refreshRows(sheet) {
    var cols = sheet.querySelector(".booklet-cols");
    if (!cols) return;
    var n = blocksOf(sheet).length;
    cols.style.setProperty("--q-rows", String(Math.max(1, Math.ceil(n / 2))));
  }

  function blockOverflows(block) {
    if (block.scrollHeight > block.clientHeight + 2) return true;
    var body = block.querySelector(".q-body") || block;
    var box = block.getBoundingClientRect();
    var inner = body.getBoundingClientRect();
    return inner.bottom > box.bottom + 1 || inner.height > box.height + 1;
  }

  function sheetOverflows(sheet) {
    var foot = sheet.querySelector(".q-sheet-foot");
    var limit = foot
      ? foot.getBoundingClientRect().top
      : sheet.getBoundingClientRect().bottom;
    return blocksOf(sheet).some(function (block) {
      return blockOverflows(block) || block.getBoundingClientRect().bottom > limit - 1;
    });
  }

  function fitAlone(block) {
    var scale = 1;
    block.style.zoom = "1";
    while (scale > 0.5 && blockOverflows(block)) {
      scale = Math.round((scale - 0.05) * 100) / 100;
      block.style.zoom = String(scale);
    }
  }

  function continuationSheet(sheet) {
    var next = sheet.cloneNode(true);
    next.querySelectorAll(".q-block, .pe-float, .q-sheet-done").forEach(function (el) {
      el.remove();
    });
    var head = next.querySelector(".q-sheet-head");
    if (head) {
      head.classList.remove("is-start");
      head.classList.add("is-cont");
      var badge = head.querySelector(".q-sheet-badge");
      var banner = badge ? badge.textContent : "DENEME SINAVI";
      head.innerHTML = "";
      var rule = document.createElement("span");
      rule.className = "q-sheet-rule";
      rule.setAttribute("aria-hidden", "true");
      var ribbon = document.createElement("span");
      ribbon.className = "q-sheet-ribbon";
      ribbon.textContent = banner;
      head.appendChild(rule);
      head.appendChild(ribbon);
    }
    var cols = next.querySelector(".booklet-cols");
    if (cols) cols.replaceChildren();
    var key = sheet.getAttribute("data-float-page") || "q";
    next.setAttribute("data-float-page", key + "-devam");
    sheet.after(next);
    return next;
  }

  function paginateSheet(sheet) {
    var guard = 0;
    while (sheetOverflows(sheet) && guard < 24) {
      guard += 1;
      var blocks = blocksOf(sheet);
      if (blocks.length <= 1) {
        if (blocks[0]) fitAlone(blocks[0]);
        break;
      }
      var mover = blocks[blocks.length - 1];
      var next = sheet.nextElementSibling;
      if (!next || !next.classList.contains("q-sheet") || next.getAttribute("data-split-from") !== (sheet.getAttribute("data-float-page") || "")) {
        next = continuationSheet(sheet);
        next.setAttribute("data-split-from", sheet.getAttribute("data-float-page") || "");
      }
      var cols = next.querySelector(".booklet-cols");
      cols.insertBefore(mover, cols.firstChild);
      refreshRows(sheet);
      refreshRows(next);
    }
  }

  function renumber() {
    var sheets = document.querySelectorAll(".sheet.q-sheet");
    var start = 2;
    var first = sheets[0] && sheets[0].querySelector(".q-sheet-pg");
    if (first && first.textContent.trim()) {
      start = parseInt(first.textContent, 10) || 2;
    }
    var done = document.querySelector(".sheet.q-sheet .q-sheet-done");
    sheets.forEach(function (sheet, i) {
      var pg = sheet.querySelector(".q-sheet-pg");
      if (pg) pg.textContent = String(start + i);
      var mark = sheet.querySelector(".q-sheet-done");
      if (mark && i !== sheets.length - 1) mark.remove();
    });
    var last = sheets[sheets.length - 1];
    if (done && last && !last.querySelector(".q-sheet-done")) {
      var foot = last.querySelector(".q-sheet-foot");
      if (foot) last.insertBefore(done, foot);
      else last.appendChild(done);
    }
  }

  function run() {
    var guard = 0;
    var moved = true;
    while (moved && guard < 40) {
      guard += 1;
      moved = false;
      Array.prototype.slice.call(document.querySelectorAll(".sheet.q-sheet")).forEach(function (sheet) {
        var before = blocksOf(sheet).length;
        paginateSheet(sheet);
        if (blocksOf(sheet).length !== before) moved = true;
      });
    }
    renumber();
  }

  function whenReady(fn) {
    var imgs = Array.prototype.slice.call(document.querySelectorAll(".q-sheet img"));
    var left = imgs.length;
    if (!left) {
      fn();
      return;
    }
    imgs.forEach(function (img) {
      if (img.complete) {
        left -= 1;
        if (!left) fn();
        return;
      }
      img.addEventListener("load", function () {
        left -= 1;
        if (!left) fn();
      });
      img.addEventListener("error", function () {
        left -= 1;
        if (!left) fn();
      });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { whenReady(run); });
  } else {
    whenReady(run);
  }
  window.addEventListener("beforeprint", run);
})();
