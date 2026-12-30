(function () {
  var btn = document.querySelector("[data-dl-pack]");
  if (!btn) return;
  var error = document.querySelector("[data-dl-error]");

  function pendingKinds() {
    return fetch(window.location.href, { credentials: "same-origin", cache: "no-store" })
      .then(function (res) { return res.text(); })
      .then(function (html) {
        var doc = new DOMParser().parseFromString(html, "text/html");
        var el = doc.querySelector("[data-dl-pack]");
        return el ? el.getAttribute("data-kinds").split(",") : [];
      });
  }

  function wait(ms) {
    return new Promise(function (resolve) { setTimeout(resolve, ms); });
  }

  // Sıralama, önizlemedeki gerçek soru yükseklikleriyle yapılır.
  function pack(kind) {
    var frame = document.createElement("iframe");
    frame.className = "dl-frame";
    frame.setAttribute("aria-hidden", "true");
    frame.tabIndex = -1;
    frame.src = btn.getAttribute("data-dl-pack") + "?gomulu=1&kitapcik=" + kind;
    document.body.appendChild(frame);
    var tries = 0;
    var kicked = false;
    function poll() {
      tries += 1;
      return wait(1000).then(pendingKinds).then(function (left) {
        if (left.indexOf(kind) === -1) return;
        // Önizleme aynı oturumda otomatik sıralamayı ikinci kez denemez.
        if (!kicked && tries >= 4) {
          var doc = frame.contentDocument;
          var inner = doc && doc.readyState === "complete" && doc.getElementById("pe-auto-pack");
          if (inner) {
            kicked = true;
            inner.click();
          }
        }
        if (tries > 25) throw new Error("timeout");
        return poll();
      });
    }
    return poll().finally(function () { frame.remove(); });
  }

  btn.addEventListener("click", function () {
    btn.disabled = true;
    error.hidden = true;
    var chain = Promise.resolve();
    btn.getAttribute("data-kinds").split(",").forEach(function (kind) {
      chain = chain.then(function () {
        btn.textContent = kind + " kitapçığı sıralanıyor…";
        return pack(kind);
      });
    });
    chain.then(function () { window.location.reload(); }).catch(function () {
      btn.disabled = false;
      btn.textContent = "Sayfa tasarrufuyla sırala";
      error.hidden = false;
    });
  });
})();
