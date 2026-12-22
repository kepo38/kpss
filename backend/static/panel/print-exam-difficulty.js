(function () {
  var box = document.getElementById("pe-mix");
  var ta = document.getElementById("print-exam-ids");
  if (!box || !ta) return;

  var labels = { easy: "Kolay", medium: "Orta", hard: "Zor" };
  var order = ["easy", "medium", "hard"];

  function targets(total) {
    if (!total) return { easy: 0, medium: 0, hard: 0 };
    var raw = [
      ["easy", total * 0.3],
      ["medium", total * 0.5],
      ["hard", total * 0.2]
    ];
    var counts = { easy: 0, medium: 0, hard: 0 };
    raw.forEach(function (row) { counts[row[0]] = Math.floor(row[1]); });
    var remain = total - counts.easy - counts.medium - counts.hard;
    raw.slice().sort(function (a, b) {
      var fa = a[1] - Math.floor(a[1]);
      var fb = b[1] - Math.floor(b[1]);
      if (fb !== fa) return fb - fa;
      if (a[0] === "medium") return -1;
      if (b[0] === "medium") return 1;
      if (a[0] === "easy") return -1;
      if (b[0] === "easy") return 1;
      return 0;
    }).forEach(function (row) {
      if (remain <= 0) return;
      counts[row[0]] += 1;
      remain -= 1;
    });
    return counts;
  }

  function selected() {
    var ids = ta.value.split(/\s+/).map(function (s) { return s.trim(); }).filter(Boolean);
    var byId = {};
    document.querySelectorAll("input[data-pid]").forEach(function (input) {
      byId[input.getAttribute("data-pid")] = input;
    });
    return ids.map(function (id) {
      var input = byId[id];
      return {
        id: id,
        level: input ? (input.getAttribute("data-difficulty") || "medium") : "medium",
        stem: input ? (input.getAttribute("data-stem") || "") : ""
      };
    });
  }

  function refresh() {
    var rows = selected();
    var total = rows.length;
    var want = targets(total);
    var have = { easy: 0, medium: 0, hard: 0 };
    var grouped = { easy: [], medium: [], hard: [] };
    rows.forEach(function (row) {
      var level = have[row.level] == null ? "medium" : row.level;
      have[level] += 1;
      grouped[level].push(row);
    });
    var summary = box.querySelector("[data-mix-summary]");
    var warn = box.querySelector("[data-mix-warn]");
    if (!total) {
      if (summary) summary.textContent = "Soru eklenince dağılım %30 kolay, %50 orta, %20 zor olmalı.";
      if (warn) warn.hidden = true;
      box.classList.remove("is-bad");
      box.classList.add("is-ok");
      return;
    }
    if (summary) {
      summary.textContent = "Hedef: " + want.easy + " kolay, " + want.medium + " orta, " + want.hard + " zor. Seçili: " + have.easy + " kolay, " + have.medium + " orta, " + have.hard + " zor.";
    }
    var ok = order.every(function (level) { return have[level] === want[level]; });
    box.classList.toggle("is-ok", ok);
    box.classList.toggle("is-bad", !ok);
    if (!warn) return;
    if (ok) {
      warn.hidden = true;
      warn.textContent = "";
      return;
    }
    var missing = order.filter(function (level) { return have[level] < want[level]; });
    var parts = ["Dağılım uymuyor. Kaydetmeden önce şu soruları değiştirin."];
    order.forEach(function (level) {
      var extra = have[level] - want[level];
      if (extra <= 0) return;
      var names = grouped[level].slice(0, extra).map(function (row) {
        return row.id + (row.stem ? " (" + row.stem + ")" : "");
      });
      var wantLabel = missing.map(function (item) { return labels[item]; }).join(", ") || "diğer seviye";
      parts.push(labels[level] + " fazla (" + extra + "). Şu soruları " + wantLabel + " yapın veya değiştirin: " + names.join("; "));
    });
    warn.hidden = false;
    warn.textContent = parts.join(" ");
  }

  document.querySelectorAll(".pe-subject-pick").forEach(function (pool) {
    pool.addEventListener("change", function () { setTimeout(refresh, 0); });
  });
  ta.addEventListener("input", refresh);
  refresh();
})();
