(function () {
  function renderNode(el) {
    if (!el || !window.KpssMathRender) return;
    var raw = el.getAttribute("data-raw") || el.textContent || "";
    if (window.KpssMathRender.examDocumentHtml) {
      el.innerHTML = window.KpssMathRender.examDocumentHtml(raw);
    }
  }

  function applyTables() {
    if (!window.KpssOptionTable || !window.KpssOptionTable.apply) return;
    document.querySelectorAll(".q-block[data-table]").forEach(function (block) {
      var mode = block.getAttribute("data-table");
      if (!mode || mode === "none") return;
      var stem = block.querySelector(".q-stem");
      var lis = block.querySelectorAll(".q-options li");
      var texts = [];
      var els = [];
      lis.forEach(function (li) {
        var t = li.querySelector(".opt-text");
        texts.push(t ? t.getAttribute("data-raw") || t.textContent : "");
        els.push(t);
      });
      try {
        window.KpssOptionTable.apply({
          stem: stem ? stem.getAttribute("data-raw") || "" : "",
          stemEl: null,
          optionTexts: texts,
          optionEls: els,
          formHead: null,
        });
      } catch (err) {}
    });
  }

  function go() {
    document.querySelectorAll("[data-math]").forEach(renderNode);
    applyTables();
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
      var flush = window.peFloatFlush ? window.peFloatFlush() : Promise.resolve();
      Promise.resolve(flush).finally(function () {
        window.print();
      });
    });
  }
})();
