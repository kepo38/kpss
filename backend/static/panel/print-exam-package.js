(function () {
  var form = document.querySelector("[data-pk-form]");
  if (!form) return;
  var host = form.querySelector("[data-pk-preview]");
  var submit = form.querySelector("[data-pk-submit]");
  var timer = null;
  var seq = 0;

  function openState() {
    return Array.prototype.map.call(host.querySelectorAll("details"), function (d) { return d.open; });
  }

  function refresh() {
    var mine = ++seq;
    var query = new URLSearchParams(new FormData(form));
    query.delete("csrfmiddlewaretoken");
    query.set("onizleme", "1");
    host.classList.add("is-busy");
    submit.disabled = true;
    fetch(form.getAttribute("action") + "?" + query.toString(), { credentials: "same-origin" })
      .then(function (res) {
        if (!res.ok) throw new Error(res.status);
        return res.text();
      })
      .then(function (html) {
        if (mine !== seq) return;
        var state = openState();
        host.innerHTML = html;
        host.querySelectorAll("details").forEach(function (d, i) { d.open = !!state[i]; });
        submit.disabled = !!host.querySelector("[data-pk-error]");
      })
      .catch(function () {
        if (mine !== seq) return;
        host.innerHTML = '<p class="pk-alert">Önizleme yüklenemedi. Bir ayarı değiştirip yeniden deneyin.</p>';
        submit.disabled = false;
      })
      .finally(function () {
        if (mine === seq) host.classList.remove("is-busy");
      });
  }

  form.addEventListener("input", function (event) {
    if (event.target.name === "school_name" || event.target.name === "duration") return;
    clearTimeout(timer);
    seq += 1;
    submit.disabled = true;
    timer = setTimeout(refresh, event.target.type === "radio" ? 0 : 350);
  });
  form.addEventListener("submit", function () {
    submit.disabled = true;
    submit.textContent = "Oluşturuluyor…";
  });
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    submit.textContent = "Paketi oluştur";
    refresh();
  });
})();
