(function () {
  var box = document.getElementById("pe-mix");
  var ta = document.getElementById("print-exam-ids");
  if (!box || !ta) return;

  var labels = { easy: "Kolay", medium: "Orta", hard: "Zor" };
  var order = ["easy", "medium", "hard"];
  var shares = (box.getAttribute("data-mix-shares") || "30,50,20").split(",").map(Number);

  function targets(total) {
    if (!total) return { easy: 0, medium: 0, hard: 0 };
    var raw = [
      ["easy", total * (shares[0] / 100)],
      ["medium", total * (shares[1] / 100)],
      ["hard", total * (shares[2] / 100)]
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

  function subjectOn(slug) {
    var input = document.querySelector('input[data-include-subject][value="' + slug + '"]');
    return !input || input.checked;
  }

  function selected() {
    var ids = ta.value.split(/\s+/).map(function (s) { return s.trim(); }).filter(Boolean);
    var byId = {};
    document.querySelectorAll("input[data-pid]").forEach(function (input) {
      byId[input.getAttribute("data-pid")] = input;
    });
    return ids.map(function (id) {
      var input = byId[id];
      var slug = input ? (input.getAttribute("data-slug") || "") : "";
      var card = slug ? document.querySelector('.pe-subject-card[data-slug="' + slug + '"]') : null;
      return {
        id: id,
        slug: slug,
        name: card ? (card.getAttribute("data-name") || slug) : slug,
        level: input ? (input.getAttribute("data-difficulty") || "medium") : "medium",
        stem: input ? (input.getAttribute("data-stem") || "") : ""
      };
    }).filter(function (row) {
      return !row.slug || subjectOn(row.slug);
    });
  }

  function groupsOf(rows) {
    var grouped = [];
    var index = {};
    rows.forEach(function (row) {
      var key = row.slug || "_";
      if (index[key] == null) {
        index[key] = grouped.length;
        grouped.push({ slug: key, name: row.name || "Ders", rows: [] });
      }
      grouped[index[key]].rows.push(row);
    });
    return grouped;
  }

  function poolOf(slug) {
    return Array.prototype.map.call(
      document.querySelectorAll('input[data-pid][data-slug="' + slug + '"]'),
      function (input) {
        var label = input.closest("label");
        return {
          id: input.getAttribute("data-pid") || "",
          level: input.getAttribute("data-difficulty") || "medium",
          stem: input.getAttribute("data-stem") || "",
          input: input,
          blocked: !!(input.disabled || (label && label.hidden)),
          checked: !!input.checked
        };
      }
    ).filter(function (row) { return row.id && !row.blocked; });
  }

  function line(row) {
    return row.id + " (" + (labels[row.level] || row.level) + ")" + (row.stem ? " — " + row.stem : "");
  }

  function suggestGroup(group) {
    var want = targets(group.rows.length);
    var have = { easy: 0, medium: 0, hard: 0 };
    var selectedByLevel = { easy: [], medium: [], hard: [] };
    group.rows.forEach(function (row) {
      var level = have[row.level] == null ? "medium" : row.level;
      have[level] += 1;
      selectedByLevel[level].push(row);
    });
    var pool = poolOf(group.slug);
    var used = {};
    group.rows.forEach(function (row) { used[row.id] = true; });
    var adds = [];
    var shorts = [];
    order.forEach(function (level) {
      var need = want[level] - have[level];
      if (need <= 0) return;
      var found = pool.filter(function (row) {
        var rowLevel = order.indexOf(row.level) === -1 ? "medium" : row.level;
        return !row.checked && !used[row.id] && rowLevel === level;
      });
      found.slice(0, need).forEach(function (row) {
        used[row.id] = true;
        adds.push(row);
      });
      if (found.length < need) {
        shorts.push(labels[level] + " için havuzda " + (need - found.length) + " soru eksik");
      }
    });
    var removes = [];
    order.forEach(function (level) {
      var extra = have[level] - want[level];
      if (extra <= 0) return;
      selectedByLevel[level].slice(0, extra).forEach(function (row) {
        if (removes.length < adds.length) removes.push(row);
      });
    });
    return { adds: adds, removes: removes, shorts: shorts };
  }

  function renderSuggest(groups, ok) {
    var host = box.querySelector("[data-mix-suggest]");
    if (!host) return;
    host.innerHTML = "";
    if (ok) {
      host.hidden = true;
      return;
    }
    var plans = [];
    groups.forEach(function (group) {
      var plan = suggestGroup(group);
      if (!plan.adds.length && !plan.shorts.length) return;
      plans.push({ group: group, plan: plan });
    });
    if (!plans.length) {
      host.hidden = true;
      return;
    }
    host.hidden = false;
    var title = document.createElement("h3");
    title.textContent = "Dağılıma uygun soru önerisi";
    host.appendChild(title);
    var canApply = false;
    plans.forEach(function (item) {
      var wrap = document.createElement("div");
      wrap.className = "pe-mix-suggest-group";
      var name = document.createElement("strong");
      name.textContent = item.group.name;
      wrap.appendChild(name);
      var list = document.createElement("ul");
      var n = Math.min(item.plan.removes.length, item.plan.adds.length);
      for (var i = 0; i < n; i += 1) {
        var li = document.createElement("li");
        li.textContent = "Çıkar " + line(item.plan.removes[i]) + " · yerine " + line(item.plan.adds[i]);
        list.appendChild(li);
        canApply = true;
      }
      item.plan.shorts.forEach(function (text) {
        var li = document.createElement("li");
        li.className = "is-short";
        li.textContent = text;
        list.appendChild(li);
      });
      wrap.appendChild(list);
      host.appendChild(wrap);
    });
    if (!canApply) return;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-primary";
    btn.textContent = "Önerilen soruları seç";
    btn.addEventListener("click", function () {
      plans.forEach(function (item) {
        var n = Math.min(item.plan.removes.length, item.plan.adds.length);
        for (var i = 0; i < n; i += 1) {
          var drop = document.querySelector('input[data-pid="' + item.plan.removes[i].id + '"]');
          var take = document.querySelector('input[data-pid="' + item.plan.adds[i].id + '"]');
          if (drop && drop.checked) {
            drop.checked = false;
            drop.dispatchEvent(new Event("change", { bubbles: true }));
          }
          if (take && !take.checked && !take.disabled) {
            take.checked = true;
            take.dispatchEvent(new Event("change", { bubbles: true }));
          }
        }
      });
      refresh();
    });
    host.appendChild(btn);
  }

  function refresh() {
    var rows = selected();
    var total = rows.length;
    var summary = box.querySelector("[data-mix-summary]");
    var warn = box.querySelector("[data-mix-warn]");
    var suggest = box.querySelector("[data-mix-suggest]");
    if (!total) {
      if (summary) summary.textContent = "Her derste dağılım, o dersin soru sayısına göre %" + shares[0] + " kolay, %" + shares[1] + " orta, %" + shares[2] + " zor olmalı.";
      if (warn) warn.hidden = true;
      if (suggest) {
        suggest.hidden = true;
        suggest.innerHTML = "";
      }
      box.classList.remove("is-bad");
      box.classList.add("is-ok");
      return;
    }
    var groups = groupsOf(rows);
    var summaries = [];
    var parts = [];
    var ok = true;
    groups.forEach(function (group) {
      var want = targets(group.rows.length);
      var have = { easy: 0, medium: 0, hard: 0 };
      var byLevel = { easy: [], medium: [], hard: [] };
      group.rows.forEach(function (row) {
        var level = have[row.level] == null ? "medium" : row.level;
        have[level] += 1;
        byLevel[level].push(row);
      });
      summaries.push(
        group.name + ": hedef " + want.easy + " kolay, " + want.medium + " orta, " + want.hard + " zor; seçili " +
        have.easy + " kolay, " + have.medium + " orta, " + have.hard + " zor."
      );
      var groupOk = order.every(function (level) { return have[level] === want[level]; });
      if (groupOk) return;
      ok = false;
      var missing = order.filter(function (level) { return have[level] < want[level]; });
      parts.push(group.name + " dağılımı uymuyor.");
      order.forEach(function (level) {
        var extra = have[level] - want[level];
        if (extra <= 0) return;
        var names = byLevel[level].slice(0, extra).map(function (row) {
          return row.id + (row.stem ? " (" + row.stem + ")" : "");
        });
        var wantLabel = missing.map(function (item) { return labels[item]; }).join(", ") || "diğer seviye";
        parts.push(labels[level] + " fazla (" + extra + "). Şu soruları " + wantLabel + " yapın veya değiştirin: " + names.join("; "));
      });
    });
    if (summary) summary.textContent = summaries.join(" ");
    box.classList.toggle("is-ok", ok);
    box.classList.toggle("is-bad", !ok);
    renderSuggest(groups, ok);
    if (!warn) return;
    if (ok) {
      warn.hidden = true;
      warn.textContent = "";
      return;
    }
    warn.hidden = false;
    warn.textContent = "Uyarı: dağılım uymuyor. Yine de kaydedip yayınlayabilirsiniz. Düzeltmek için şu soruları değiştirin. " + parts.join(" ");
  }

  document.querySelectorAll(".pe-subject-pick").forEach(function (pool) {
    pool.addEventListener("change", function () { setTimeout(refresh, 0); });
  });
  document.querySelectorAll("input[data-include-subject]").forEach(function (input) {
    input.addEventListener("change", function () { setTimeout(refresh, 0); });
  });
  document.querySelectorAll("input[data-exclude-exam]").forEach(function (input) {
    input.addEventListener("change", function () { setTimeout(refresh, 0); });
  });
  ta.addEventListener("input", refresh);
  refresh();
})();
