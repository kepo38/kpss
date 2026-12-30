/* Sayfa yerleşimi ve soru sıralaması bitene kadar yazdırmayı bekletir. */
(function () {
  var holds = 0;
  var label = "";
  var BUSY = "Hazırlanıyor…";

  function button() {
    return document.getElementById("print-booklet");
  }

  function paint() {
    var busy = holds > 0;
    document.documentElement.classList.toggle("pe-print-busy", busy);
    var btn = button();
    if (!btn) return;
    if (!label) label = btn.textContent;
    btn.disabled = busy;
    btn.textContent = busy ? BUSY : label;
  }

  function hold() {
    var open = true;
    holds += 1;
    paint();
    return function () {
      if (!open) return;
      open = false;
      holds -= 1;
      paint();
    };
  }

  // İstek sürerken bekletir; sonuç sayfayı yenileyecekse yenilenene kadar açık bırakmaz.
  function track(promise, reloads) {
    var release = hold();
    return promise.then(
      function (data) {
        if (!reloads(data)) release();
        return data;
      },
      function (err) {
        release();
        throw err;
      }
    );
  }

  function imagesLoaded(maxMs) {
    var pending = Array.prototype.filter.call(document.images || [], function (img) {
      return !img.complete;
    });
    if (!pending.length) return Promise.resolve(false);
    var all = Promise.all(pending.map(function (img) {
      return new Promise(function (resolve) {
        img.addEventListener("load", resolve, { once: true });
        img.addEventListener("error", resolve, { once: true });
      });
    }));
    var cap = new Promise(function (resolve) { setTimeout(resolve, maxMs); });
    return Promise.race([all, cap]).then(function () { return true; });
  }

  window.addEventListener("keydown", function (e) {
    if (!holds || !(e.ctrlKey || e.metaKey)) return;
    if (e.code === "KeyP" || String(e.key).toLowerCase() === "p") e.preventDefault();
  }, true);

  window.PePrintReady = {
    hold: hold,
    track: track,
    imagesLoaded: imagesLoaded,
    isBusy: function () { return holds > 0; },
  };
})();
