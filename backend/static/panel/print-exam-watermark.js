(function () {
  function sizeMark(block) {
    var body = block.querySelector(".q-body");
    var mark = block.querySelector(".q-watermark-mark");
    if (!body || !mark) return;
    var w = body.clientWidth;
    var h = body.clientHeight;
    if (w <= 0 || h <= 0) return;
    var size = Math.min(120, Math.min(w * 0.72, h * 0.92));
    size = Math.max(36, Math.min(120, size));
    var fit = Math.min(w, h) / Math.SQRT2;
    if (size > fit) size = Math.max(28, fit);
    mark.style.setProperty("--q-mark", size.toFixed(1) + "px");
  }

  function sizeAll() {
    document.querySelectorAll(".q-block").forEach(sizeMark);
  }

  function start() {
    sizeAll();
    window.addEventListener("resize", sizeAll);
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(sizeAll);
    }
    window.setTimeout(sizeAll, 250);
    window.setTimeout(sizeAll, 800);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
