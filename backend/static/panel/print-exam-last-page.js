/* "TEST BİTTİ" satırı son sayfayı daraltınca taşan soruları sırayı bozmadan yerleştirir. */
(function () {
  var MIN_ZOOM = 0.8;

  // Sütundaki tek soru yerinde kalır; birkaç satırlık taşma hafif küçültmeyle giderilir.
  function shrink(col, limit) {
    var block = col.firstElementChild;
    var scale = 1;
    // offsetHeight × zoom: tarayıcıların getBoundingClientRect zoom farkından etkilenmez.
    while (scale > MIN_ZOOM && block.offsetHeight * scale > limit - 1) {
      scale = Math.round((scale - 0.02) * 100) / 100;
      block.style.zoom = String(scale);
    }
  }

  // Sonraki sayfaya geçecek soruları döndürür.
  function settle(left, right, limit, overflows) {
    while (left.children.length > 1 && overflows(left, limit)) {
      var moved = left.lastElementChild;
      left.removeChild(moved);
      right.insertBefore(moved, right.firstElementChild);
    }
    var spilled = [];
    while (right.children.length > 1 && overflows(right, limit)) {
      var last = right.lastElementChild;
      right.removeChild(last);
      spilled.unshift(last);
    }
    if (spilled.length) return spilled;
    [left, right].forEach(function (col) {
      if (col.children.length === 1 && overflows(col, limit)) shrink(col, limit);
    });
    return spilled;
  }

  window.PeLastPage = { settle: settle };
})();
