/* Soru havuzunda yeni nesil / beceri temelli etiketini tek tıkla değiştirir. */
(function () {
  var list = document.querySelector("[data-skill-csrf]");
  if (!list) return;
  var count = document.querySelector("[data-skill-count]");
  list.addEventListener("click", function (ev) {
    var btn = ev.target.closest("[data-skill-url]");
    if (!btn || btn.disabled) return;
    var next = btn.getAttribute("aria-pressed") !== "true";
    var body = new FormData();
    body.append("on", next ? "1" : "0");
    btn.disabled = true;
    fetch(btn.getAttribute("data-skill-url"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": list.getAttribute("data-skill-csrf") },
      body: body,
    })
      .then(function (res) { return res.json(); })
      .then(function (data) {
        if (!data || !data.ok) throw new Error("fail");
        btn.setAttribute("aria-pressed", data.on ? "true" : "false");
        if (count) count.textContent = String((parseInt(count.textContent, 10) || 0) + (data.on ? 1 : -1));
      })
      .catch(function () { window.alert("Etiket kaydedilemedi."); })
      .then(function () { btn.disabled = false; });
  });
})();
