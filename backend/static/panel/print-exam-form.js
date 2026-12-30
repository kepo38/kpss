(function () {
  var duration = document.querySelector('#print-exam-form input[name="duration_minutes"]');
  var presets = document.querySelectorAll("#print-exam-form [data-duration]");
  function syncDuration() {
    if (!duration) return;
    var current = String(duration.value || "");
    presets.forEach(function (btn) {
      btn.classList.toggle("is-on", btn.getAttribute("data-duration") === current);
    });
  }
  if (duration && presets.length) {
    presets.forEach(function (btn) {
      btn.addEventListener("click", function () {
        duration.value = btn.getAttribute("data-duration") || "";
        duration.dispatchEvent(new Event("input", { bubbles: true }));
        syncDuration();
      });
    });
    duration.addEventListener("input", syncDuration);
    syncDuration();
  }
  var grade = document.querySelector('#print-exam-form select[name="grade"]');
  if (grade && /\/fiziki-deneme\/yeni\/?$/.test(window.location.pathname)) {
    grade.addEventListener("change", function () {
      var next = grade.value === "3" ? "?sinif=3" : "";
      window.location.href = window.location.pathname + next;
    });
  }
  var ab = document.querySelector('input[name="make_ab_booklets"]');
  var form = document.getElementById("print-exam-form");
  if (ab && form) {
    var examMatch = (form.getAttribute("action") || window.location.pathname).match(/fiziki-deneme\/(\d+)\//);
    var examId = examMatch ? examMatch[1] : "";
    var csrf = form.querySelector("[name=csrfmiddlewaretoken]");
    function syncAb() {
      document.querySelectorAll("[data-ab-preview]").forEach(function (el) {
        el.hidden = !ab.checked;
      });
      var frame = document.getElementById("pe-book-preview");
      if (frame && !ab.checked && frame.src.indexOf("kitapcik=B") >= 0) {
        frame.src = frame.src.replace(/([?&])kitapcik=B&?/, "$1").replace(/[?&]$/, "");
      }
    }
    ab.addEventListener("change", function () {
      syncAb();
      if (!examId || !csrf) return;
      var body = new FormData();
      body.append("csrfmiddlewaretoken", csrf.value);
      if (ab.checked) body.append("make_ab_booklets", "1");
      fetch("/panel/fiziki-deneme/" + examId + "/ab-kitapcik/", {
        method: "POST",
        credentials: "same-origin",
        body: body,
      }).then(function (res) { return res.json(); }).then(function (data) {
        if (!data || !data.ok) window.alert("A/B seçimi kaydedilemedi.");
      }).catch(function () {
        window.alert("A/B seçimi kaydedilemedi.");
      });
    });
    document.querySelectorAll("[data-ab-frame]").forEach(function (el) {
      el.addEventListener("click", function (e) {
        var frame = document.getElementById("pe-book-preview");
        if (!frame || !ab.checked) return;
        e.preventDefault();
        frame.src = el.getAttribute("href") + (el.getAttribute("href").indexOf("?") >= 0 ? "&" : "?") + "gomulu=1";
      });
    });
    syncAb();
  }

  var ta = document.getElementById("print-exam-ids");
  var pool = document.getElementById("print-exam-pool");
  if (!ta || !pool) return;

  function ids() {
    return ta.value.split(/\s+/).map(function (s) { return s.trim(); }).filter(Boolean);
  }

  function setIds(list) {
    var seen = {};
    var out = [];
    list.forEach(function (id) {
      if (!id || seen[id]) return;
      seen[id] = true;
      out.push(id);
    });
    ta.value = out.join("\n");
  }

  pool.addEventListener("change", function (e) {
    var el = e.target;
    if (!el || !el.getAttribute("data-pid")) return;
    var pid = el.getAttribute("data-pid");
    var cur = ids();
    if (el.checked) {
      cur.push(pid);
    } else {
      cur = cur.filter(function (x) { return x !== pid; });
    }
    setIds(cur);
  });
})();
