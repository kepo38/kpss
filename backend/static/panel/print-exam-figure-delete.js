/* Otomatik çizimi sorudan siler (kitapçık önizlemesi ve soru formu). */
(function () {
  function csrf() {
    var el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function removeFromFrame() {
    var frame = document.querySelector("iframe.pe-q-print-frame");
    if (!frame) return;
    var doc = null;
    try { doc = frame.contentDocument; } catch (err) {}
    var fig = doc && doc.querySelector(".q-figure");
    if (fig) fig.remove();
    else frame.src = frame.src;
  }

  document.querySelectorAll("[data-figure-delete]").forEach(function (box) {
    var inBooklet = box.classList.contains("q-figure");
    var btn = box.querySelector(".pe-figure-del");
    if (!btn) {
      btn = document.createElement("button");
      btn.type = "button";
      btn.className = "pe-figure-del";
      btn.textContent = "Çizimi Sil";
      box.appendChild(btn);
    }
    btn.addEventListener("click", function (ev) {
      ev.preventDefault();
      ev.stopPropagation();
      if (!window.confirm("Bu otomatik çizim sorudan tamamen silinsin mi? Soru metni ve şıklar kalır.")) return;
      btn.disabled = true;
      fetch(box.getAttribute("data-figure-delete"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRFToken": csrf() },
      })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (!data || !data.ok) throw new Error("fail");
          box.remove();
          if (inBooklet) window.dispatchEvent(new Event("beforeprint"));
          else removeFromFrame();
        })
        .catch(function () {
          btn.disabled = false;
          window.alert("Çizim silinemedi.");
        });
    });
  });
})();
