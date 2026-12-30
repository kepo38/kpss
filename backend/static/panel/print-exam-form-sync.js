/* Deneme formu: Enter ile yanlışlıkla doldurmayı önler, toplu çıkarmayı onaylatır, önizleme sırasını birleştirir. */
(function () {
  var form = document.getElementById("print-exam-form");
  var ta = document.getElementById("print-exam-ids");
  if (!form || !ta) return;
  var base = form.querySelector('input[name="base_ids"]');
  var grade = form.querySelector('select[name="grade"]');
  var savedGrade = (document.currentScript && document.currentScript.getAttribute("data-grade")) || "";

  function list(text) {
    return String(text || "").split(/[\s,]+/).filter(Boolean);
  }
  function bank(value) { return String(value) === "3" ? 3 : 4; }

  // Formun ilk gönder düğmesi "Hepsini otomatik doldur".
  form.addEventListener("keydown", function (e) {
    var el = e.target;
    if (e.key !== "Enter" || e.isComposing || !el || el.tagName !== "INPUT") return;
    if (el.type === "submit" || el.type === "button") return;
    e.preventDefault();
  });

  form.addEventListener("submit", function (e) {
    var count = list(base && base.value).length;
    if (!count) return;
    var action = (e.submitter && e.submitter.value) || "save";
    var ask = "";
    if (savedGrade && grade && bank(grade.value) !== bank(savedGrade)) {
      ask = "Sınıf değişiyor. Denemedeki " + count + " soru çıkarılacak. Devam edilsin mi?";
    } else if (action === "save" && !list(ta.value).length) {
      ask = "Denemedeki " + count + " sorunun tamamı çıkarılacak. Devam edilsin mi?";
    }
    if (ask && !window.confirm(ask)) e.preventDefault();
  });

  // Önizlemede değişen sırayı alırken kaydedilmemiş seçimleri korur.
  window.peSyncIds = function (current) {
    if (!base) { ta.value = current.join("\n"); return; }
    var before = list(base.value);
    var now = list(ta.value);
    var merged = current.filter(function (id) {
      return before.indexOf(id) === -1 || now.indexOf(id) !== -1;
    });
    now.forEach(function (id) {
      if (before.indexOf(id) === -1 && merged.indexOf(id) === -1) merged.push(id);
    });
    base.value = current.join(" ");
    ta.value = merged.join("\n");
  };
})();
