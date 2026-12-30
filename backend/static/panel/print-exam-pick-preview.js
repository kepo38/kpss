(function () {
  var panel = document.getElementById("pe-q-preview");
  if (!panel) return;
  var frame = document.getElementById("pe-book-preview");
  var pendingPid = "";

  function renderMath(root) {
    if (!window.KpssMathRender || !window.KpssMathRender.examDocumentHtml) return;
    root.querySelectorAll("[data-math]").forEach(function (el) {
      var raw = el.getAttribute("data-raw") || "";
      el.innerHTML =
        window.PeOptionRender && el.closest(".q-options")
          ? window.PeOptionRender.html(raw)
          : window.KpssMathRender.examDocumentHtml(raw);
    });
  }

  function fitBooklet() {
    if (!frame) return;
    try {
      var doc = frame.contentDocument;
      var sheet = doc && doc.querySelector(".sheet");
      if (!sheet) return;
      doc.body.style.zoom = "1";
      var scale = Math.min(1, (frame.clientWidth - 6) / sheet.offsetWidth);
      doc.body.style.zoom = String(Math.max(0.35, scale));
    } catch (err) {}
  }

  function focusBooklet(pid) {
    pendingPid = pid || "";
    if (!frame || !pendingPid) return;
    try {
      var doc = frame.contentDocument;
      if (!doc) return;
      var hit = doc.querySelector('.q-block[data-public-id="' + pendingPid + '"]');
      if (hit) hit.scrollIntoView({ block: "center" });
    } catch (err) {}
  }

  if (frame) {
    frame.addEventListener("load", function () {
      fitBooklet();
      focusBooklet(pendingPid);
    });
    window.addEventListener("resize", fitBooklet);
  }

  function show(data) {
    panel.replaceChildren();
    var stem = document.createElement("div");
    stem.className = "q-stem";
    stem.setAttribute("data-math", "");
    stem.setAttribute("data-raw", data.stem || "");
    stem.textContent = data.stem || "";
    panel.appendChild(stem);
    if (data.image) {
      var img = document.createElement("img");
      img.src = data.image;
      img.alt = "";
      panel.appendChild(img);
    }
    var list = document.createElement("ul");
    list.className = "q-options";
    (data.options || []).forEach(function (opt) {
      var li = document.createElement("li");
      var letEl = document.createElement("span");
      letEl.className = "let";
      letEl.textContent = (opt.letter || "") + ")";
      var text = document.createElement("span");
      text.setAttribute("data-math", "");
      text.setAttribute("data-raw", opt.text || "");
      text.textContent = opt.text || "";
      li.appendChild(letEl);
      li.appendChild(text);
      list.appendChild(li);
    });
    panel.appendChild(list);
    renderMath(panel);
  }

  document.querySelectorAll(".pe-subject-pick").forEach(function (pool) {
    pool.addEventListener("click", function (e) {
      var label = e.target.closest("label.check");
      if (!label) return;
      var box = label.querySelector("input[data-qid]");
      if (!box) return;
      if (e.target !== box) e.preventDefault();
      document.querySelectorAll(".pe-subject-pick label.check.is-preview").forEach(function (el) {
        el.classList.remove("is-preview");
      });
      label.classList.add("is-preview");
      var qid = box.getAttribute("data-qid");
      var pid = box.getAttribute("data-pid") || "";
      panel.innerHTML = '<p class="hint">Soru yükleniyor…</p>';
      fetch("/panel/fiziki-deneme/soru/" + encodeURIComponent(qid) + "/onizleme/", {
        credentials: "same-origin",
      })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (!data || !data.ok) {
            panel.innerHTML = '<p class="hint">Soru önizlemesi alınamadı.</p>';
            return;
          }
          show(data);
          focusBooklet(pid);
        })
        .catch(function () {
          panel.innerHTML = '<p class="hint">Soru önizlemesi alınamadı.</p>';
        });
    });
  });
})();
