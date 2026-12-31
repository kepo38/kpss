/* Bu Soru Kullanılabilir kapalıyken Kaydet, sorunun havuzda görünmeyeceğini bildirir. */
(function () {
  var box = document.querySelector('input[name="is_published"]');
  var form = box && box.form;
  if (!form || !box) return;
  form.addEventListener("submit", function (e) {
    if (box.checked) return;
    var ok = window.confirm(
      "Bu Soru Kullanılabilir işaretli değil. Kaydederseniz soru taslak kalır; deneme ve kitapçık havuzunda görünmez. Yine de kaydedilsin mi?"
    );
    if (!ok) e.preventDefault();
  });
})();
