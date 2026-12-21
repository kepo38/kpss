(function () {
  var ta = document.getElementById("print-exam-ids");
  if (!ta) return;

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

  function refreshCard(card) {
    var slug = card.getAttribute("data-slug");
    var target = parseInt(card.getAttribute("data-target") || "0", 10) || 0;
    var boxes = card.querySelectorAll('input[data-pid][data-slug="' + slug + '"]');
    var count = 0;
    boxes.forEach(function (box) {
      if (box.checked) count += 1;
    });
    var label = card.querySelector("[data-count]");
    if (label) label.textContent = count + " / " + target;
    var bar = card.querySelector("[data-bar]");
    if (bar) bar.style.width = (target ? Math.min(100, Math.round((count / target) * 100)) : 0) + "%";
    var miss = card.querySelector("[data-missing]");
    if (miss) {
      var left = Math.max(0, target - count);
      miss.textContent = left ? left + " soru eksik" : "Kota tamam";
      miss.classList.toggle("is-short", left > 0);
    }
  }

  document.querySelectorAll(".pe-subject-card").forEach(function (card) {
    refreshCard(card);
    var toggle = card.querySelector("[data-pick]");
    if (toggle) {
      toggle.addEventListener("click", function () {
        card.classList.toggle("is-open");
      });
    }
  });

  document.querySelectorAll(".pe-subject-pick").forEach(function (pool) {
    pool.addEventListener("change", function (e) {
      var el = e.target;
      if (!el || !el.getAttribute("data-pid")) return;
      var pid = el.getAttribute("data-pid");
      var cur = ids();
      if (el.checked) cur.push(pid);
      else cur = cur.filter(function (x) { return x !== pid; });
      setIds(cur);
      var card = el.closest(".pe-subject-card");
      if (card) refreshCard(card);
    });
  });
})();
