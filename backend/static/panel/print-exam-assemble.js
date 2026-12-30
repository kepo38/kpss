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

  function subjectOn(slug) {
    var box = document.querySelector('input[data-include-subject][value="' + slug + '"]');
    return !box || box.checked;
  }

  function excludedExamIds() {
    return Array.prototype.map.call(
      document.querySelectorAll("input[data-exclude-exam]:checked"),
      function (box) { return String(box.value); }
    );
  }

  function questionBlocked(box) {
    var used = (box.getAttribute("data-used-exams") || "").split(",").filter(Boolean);
    if (!used.length) return false;
    var excluded = excludedExamIds();
    return used.some(function (id) { return excluded.indexOf(id) !== -1; });
  }

  function applyExclusion() {
    var changed = false;
    document.querySelectorAll("input[data-pid]").forEach(function (box) {
      var blocked = questionBlocked(box);
      var label = box.closest("label");
      if (label) label.hidden = blocked;
      if (blocked && box.checked) {
        box.checked = false;
        changed = true;
      }
    });
    if (changed) {
      setIds(ids().filter(function (pid) {
        var box = document.querySelector('input[data-pid="' + pid + '"]');
        return box && !questionBlocked(box);
      }));
      if (typeof rebuildIdsByOrder === "function") rebuildIdsByOrder();
    }
    document.querySelectorAll(".pe-subject-card").forEach(refreshCard);
  }

  function refreshCard(card) {
    var slug = card.getAttribute("data-slug");
    var target = parseInt(card.getAttribute("data-target") || "0", 10) || 0;
    var on = subjectOn(slug);
    var boxes = card.querySelectorAll('input[data-pid][data-slug="' + slug + '"]');
    var count = 0;
    var poolN = 0;
    boxes.forEach(function (box) {
      var blocked = questionBlocked(box);
      box.disabled = !on || blocked;
      if (!blocked) poolN += 1;
      if (on && !blocked && box.checked) count += 1;
    });
    if (window.pePickPending) poolN += window.pePickPending(card);
    card.classList.toggle("is-off", !on);
    var poolCount = card.querySelector("[data-pool-count]");
    if (poolCount) poolCount.textContent = String(poolN);
    var poolShort = card.querySelector("[data-pool-short]");
    if (poolShort) {
      var shortN = Math.max(0, target - poolN);
      poolShort.hidden = !on || shortN === 0;
      poolShort.textContent = " · havuz kotadan " + shortN + " eksik";
    }
    var label = card.querySelector("[data-count]");
    if (label) label.textContent = count + " / " + target;
    var bar = card.querySelector("[data-bar]");
    if (bar) bar.style.width = (target ? Math.min(100, Math.round((count / target) * 100)) : 0) + "%";
    var miss = card.querySelector("[data-missing]");
    if (miss) {
      if (!on) {
        miss.textContent = "Denemeye eklenmez";
        miss.classList.remove("is-short");
      } else {
        var left = Math.max(0, target - count);
        var extra = Math.max(0, count - target);
        miss.textContent = extra ? extra + " soru fazla" : left ? left + " soru eksik" : "Kota tamam";
        miss.classList.toggle("is-short", left > 0 || extra > 0);
      }
    }
  }

  window.peRefreshCard = refreshCard;
  document.querySelectorAll(".pe-subject-card").forEach(function (card) {
    refreshCard(card);
    var toggle = card.querySelector("[data-pick]");
    if (toggle) {
      toggle.addEventListener("click", function () {
        card.classList.toggle("is-open");
      });
    }
    var countInput = card.querySelector("[data-subject-count]");
    if (countInput) {
      countInput.addEventListener("input", function () {
        var next = parseInt(countInput.value || "0", 10);
        if (isNaN(next) || next < 0) next = 0;
        card.setAttribute("data-target", String(next));
        refreshCard(card);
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
      if (typeof rebuildIdsByOrder === "function") rebuildIdsByOrder();
      var card = el.closest(".pe-subject-card");
      if (card) refreshCard(card);
    });
  });

  var orderRoot = document.getElementById("pe-subject-order");
  var orderField = document.getElementById("pe-subject-order-field");
  var assemble = document.querySelector(".pe-assemble");

  function orderSlugs() {
    if (!orderRoot) return [];
    return Array.prototype.map.call(
      orderRoot.querySelectorAll("[data-order-list] li[data-slug]"),
      function (li) { return li.getAttribute("data-slug"); }
    );
  }

  function slugOfPid(pid) {
    var box = document.querySelector('input[data-pid="' + pid + '"]');
    return box ? (box.getAttribute("data-slug") || "") : "";
  }

  function rebuildIdsByOrder() {
    var slugs = orderSlugs();
    var grouped = {};
    var extra = [];
    slugs.forEach(function (slug) { grouped[slug] = []; });
    ids().forEach(function (pid) {
      var slug = slugOfPid(pid);
      if (slug && !subjectOn(slug)) return;
      if (slug && grouped[slug]) grouped[slug].push(pid);
      else extra.push(pid);
    });
    var out = [];
    slugs.forEach(function (slug) { out = out.concat(grouped[slug]); });
    setIds(out.concat(extra));
  }

  function syncOrderUi() {
    if (!orderRoot) return;
    var items = orderRoot.querySelectorAll("[data-order-list] li[data-slug]");
    items.forEach(function (li, i) {
      var n = li.querySelector("[data-order-n]");
      if (n) n.textContent = String(i + 1);
      var up = li.querySelector("[data-order-up]");
      var down = li.querySelector("[data-order-down]");
      if (up) up.disabled = i === 0;
      if (down) down.disabled = i === items.length - 1;
    });
    if (orderRoot) {
      orderRoot.querySelectorAll("[data-order-list] li[data-slug]").forEach(function (li) {
        li.classList.toggle("is-off", !subjectOn(li.getAttribute("data-slug")));
      });
    }
    if (orderField) orderField.value = orderSlugs().join(",");
    if (assemble) {
      orderSlugs().forEach(function (slug) {
        var card = assemble.querySelector('.pe-subject-card[data-slug="' + slug + '"]');
        if (card) assemble.appendChild(card);
      });
    }
    rebuildIdsByOrder();
  }

  document.querySelectorAll("input[data-exclude-exam]").forEach(function (box) {
    box.addEventListener("change", applyExclusion);
  });
  applyExclusion();

  document.querySelectorAll("input[data-include-subject]").forEach(function (box) {
    box.addEventListener("change", function () {
      var slug = box.value;
      if (!box.checked) {
        document.querySelectorAll('input[data-pid][data-slug="' + slug + '"]').forEach(function (input) {
          input.checked = false;
        });
      }
      var card = document.querySelector('.pe-subject-card[data-slug="' + slug + '"]');
      if (card) refreshCard(card);
      rebuildIdsByOrder();
      if (orderRoot) {
        var li = orderRoot.querySelector('li[data-slug="' + slug + '"]');
        if (li) li.classList.toggle("is-off", !box.checked);
      }
      ta.dispatchEvent(new Event("input"));
    });
  });

  if (orderRoot) {
    orderRoot.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-order-up], [data-order-down]");
      if (!btn || btn.disabled) return;
      var li = btn.closest("li[data-slug]");
      var list = orderRoot.querySelector("[data-order-list]");
      if (!li || !list) return;
      if (btn.hasAttribute("data-order-up") && li.previousElementSibling) {
        list.insertBefore(li, li.previousElementSibling);
      } else if (btn.hasAttribute("data-order-down") && li.nextElementSibling) {
        list.insertBefore(li.nextElementSibling, li);
      }
      syncOrderUi();
    });
    syncOrderUi();
  }
})();
