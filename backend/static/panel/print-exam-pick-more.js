/* Seçim listesine sonraki soruları ekler, konuya göre süzer ve dersin tamamında arar. Yüklenen satırlar yerinde kalır. */
(function () {
  var ta = document.getElementById("print-exam-ids");
  if (!ta) return;

  function excluded() {
    return Array.prototype.map.call(
      document.querySelectorAll("input[data-exclude-exam]:checked"),
      function (box) { return String(box.value); }
    );
  }

  function blocked(used) {
    if (!used) return false;
    var ex = excluded();
    return used.split(",").some(function (id) { return ex.indexOf(id) !== -1; });
  }

  window.pePickPending = function (card) {
    var bar = card.querySelector("[data-pick-more]");
    if (!bar || !bar.pePending) return 0;
    return Object.keys(bar.pePending).filter(function (pid) {
      return !blocked(bar.pePending[pid]);
    }).length;
  };

  document.querySelectorAll("[data-pick-more]").forEach(function (bar) {
    var card = bar.closest(".pe-subject-card");
    var list = card.querySelector(".pe-subject-pick");
    var search = bar.querySelector("[data-pick-search]");
    var topic = bar.querySelector("[data-pick-topic]");
    var load = bar.querySelector("[data-pick-load]");
    var status = bar.querySelector("[data-pick-status]");
    var rawOffset = bar.getAttribute("data-offset");
    var next = rawOffset === null ? null : (parseInt(rawOffset, 10) || 0);
    var query = "";
    var konu = "";
    var searchNext = null;
    var hits = {};
    var total = 0;
    var seq = 0;
    var timer = 0;
    bar.pePending = JSON.parse(bar.getAttribute("data-usage") || "{}");

    function boxes() { return list.querySelectorAll("input[data-pid]"); }

    function narrowed() { return !!(query || konu); }

    function paint(message) {
      var shown = 0;
      boxes().forEach(function (box) {
        var label = box.closest("label");
        var out = narrowed() && !hits[box.getAttribute("data-pid")];
        label.classList.toggle("is-filtered", out);
        if (!out && !label.hidden) shown += 1;
      });
      load.hidden = (narrowed() ? searchNext : next) === null;
      if (message) status.textContent = message;
      else if (narrowed()) status.textContent = total ? total + " sonuç" : "Sonuç bulunamadı.";
      else status.textContent = shown + " soru listede";
    }

    function add(html) {
      var have = {};
      boxes().forEach(function (box) { have[box.getAttribute("data-pid")] = true; });
      var chosen = ta.value.split(/\s+/);
      var tpl = document.createElement("template");
      tpl.innerHTML = html;
      var added = 0;
      tpl.content.querySelectorAll("input[data-pid]").forEach(function (box) {
        var pid = box.getAttribute("data-pid");
        var label = box.closest("label");
        if (narrowed()) hits[pid] = true;
        if (have[pid]) return;
        var off = blocked(box.getAttribute("data-used-exams"));
        label.hidden = off;
        box.checked = !off && chosen.indexOf(pid) !== -1;
        delete bar.pePending[pid];
        list.appendChild(label);
        if (!off) added += 1;
      });
      if (window.peRefreshCard) window.peRefreshCard(card);
      ta.dispatchEvent(new Event("input"));
      return added;
    }

    function fetchPage(offset) {
      var mine = ++seq;
      load.disabled = true;
      status.textContent = "Yükleniyor…";
      var url = bar.getAttribute("data-url") + "&offset=" + offset +
        (query ? "&q=" + encodeURIComponent(query) : "") +
        (konu ? "&konu=" + encodeURIComponent(konu) : "");
      fetch(url, { credentials: "same-origin" })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (mine !== seq) return;
          if (!data.ok) throw new Error("load");
          var added = add(data.html);
          if (narrowed()) {
            searchNext = data.next;
            total = data.total;
          } else {
            next = data.next;
            if (!added && next !== null) { fetchPage(next); return; }
          }
          load.disabled = false;
          paint();
        })
        .catch(function () {
          if (mine !== seq) return;
          load.disabled = false;
          if (narrowed()) searchNext = offset;
          paint("Sorular yüklenemedi. Yeniden deneyin.");
        });
    }

    function runFilter() {
      var value = search.value.trim();
      var chosen = topic.value;
      if (value === query && chosen === konu) return;
      seq += 1;
      query = value;
      konu = chosen;
      hits = {};
      searchNext = null;
      load.disabled = false;
      list.scrollTop = 0;
      if (narrowed()) fetchPage(0);
      else paint();
    }

    load.addEventListener("click", function () {
      fetchPage(narrowed() ? searchNext : next);
    });
    search.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(runFilter, 300);
    });
    search.addEventListener("keydown", function (e) {
      if (e.key !== "Enter") return;
      e.preventDefault();
      clearTimeout(timer);
      runFilter();
    });
    topic.addEventListener("change", function () {
      clearTimeout(timer);
      runFilter();
    });

    function fill() {
      if (load.disabled) return;
      if (!narrowed() && next !== null && !list.querySelector("label.check:not([hidden])")) fetchPage(next);
      else paint();
    }
    card.querySelector("[data-pick]").addEventListener("click", fill);
    document.querySelectorAll("input[data-exclude-exam]").forEach(function (box) {
      box.addEventListener("change", function () { setTimeout(fill, 0); });
    });
  });
})();
