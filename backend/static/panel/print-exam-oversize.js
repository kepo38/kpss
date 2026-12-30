/* Sütuna sığmayan soruyu 13 punto yazıyı koruyarak yerleştirir: tam sayfa genişliği, gerekirse yalnız görselleri küçültme. */
(function () {
  var MIN_MEDIA_SCALE = 0.45;
  var MIN_ZOOM = 0.5;

  function refitOptions(block) {
    if (window.PePrintRender && window.PePrintRender.fitOptionRows) {
      window.PePrintRender.fitOptionRows(block);
    }
  }

  function reset(block) {
    block.style.zoom = "1";
    if (!block.classList.contains("is-wide")) return;
    block.classList.remove("is-wide");
    block.querySelectorAll(".is-fit, .is-fit-media").forEach(function (el) {
      el.classList.remove("is-fit", "is-fit-media");
      el.style.removeProperty("--q-fit-w");
    });
  }

  function resetAll() {
    document.querySelectorAll(".booklet-cols.is-wide").forEach(function (cols) {
      cols.classList.remove("is-wide");
    });
    document.querySelectorAll(".q-block").forEach(reset);
  }

  function isWide(block) {
    return block.classList.contains("is-wide");
  }

  // offsetHeight × zoom: tarayıcıların getBoundingClientRect zoom farkından etkilenmez.
  function heightOf(block) {
    return block.offsetHeight * (parseFloat(block.style.zoom) || 1);
  }

  function overflows(block, limit) {
    return heightOf(block) > limit - 1;
  }

  function mediaOf(block) {
    var list = [];
    block.querySelectorAll(".q-image").forEach(function (box) {
      var frame = box.querySelector(".q-image-frame");
      if (box.hidden || !frame || frame.offsetWidth < 1) return;
      list.push({ el: box, cls: "is-fit", w: frame.offsetWidth });
    });
    block.querySelectorAll(".q-map img, .q-figure > svg").forEach(function (el) {
      var w = parseFloat(window.getComputedStyle(el).width) || 0;
      if (w < 1) return;
      list.push({ el: el, cls: "is-fit-media", w: w });
    });
    return list;
  }

  function scaleMedia(media, scale) {
    media.forEach(function (m) {
      m.el.classList.add(m.cls);
      m.el.style.setProperty("--q-fit-w", Math.floor(m.w * scale) + "px");
    });
  }

  function shrinkMedia(block, limit) {
    var media = mediaOf(block);
    if (!media.length) return;
    var lo = MIN_MEDIA_SCALE;
    var hi = 1;
    scaleMedia(media, lo);
    if (overflows(block, limit)) return;
    for (var i = 0; i < 7; i++) {
      var mid = (lo + hi) / 2;
      scaleMedia(media, mid);
      if (overflows(block, limit)) hi = mid;
      else lo = mid;
    }
    scaleMedia(media, lo);
  }

  function zoomLastResort(block, limit) {
    var scale = 1;
    while (scale > MIN_ZOOM && overflows(block, limit)) {
      scale = Math.round((scale - 0.05) * 100) / 100;
      block.style.zoom = String(scale);
    }
  }

  function fit(block, cols, col) {
    reset(block);
    cols.classList.add("is-wide");
    block.classList.add("is-wide");
    refitOptions(block);
    var limit = Math.max(100, col.clientHeight);
    if (overflows(block, limit)) shrinkMedia(block, limit);
    if (overflows(block, limit)) zoomLastResort(block, limit);
  }

  // "TEST BİTTİ" eklendikten sonra daralan alana yeniden sığdırır.
  function refit(cols, col) {
    var block = col.firstElementChild;
    if (!block || !isWide(block)) return;
    if (overflows(block, Math.max(100, col.clientHeight))) fit(block, cols, col);
  }

  window.PeOversize = {
    resetAll: resetAll,
    isWide: isWide,
    fit: fit,
    refit: refit,
  };
})();
