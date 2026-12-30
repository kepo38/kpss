(function () {
  var bootEl = document.getElementById("pe-float-bootstrap");
  if (!bootEl) return;
  var boot = {};
  try {
    boot = JSON.parse(bootEl.textContent || "{}");
  } catch (err) {
    return;
  }
  var url = boot.layoutUrl || "";
  var kind = boot.kind || "A";
  var csrf = boot.csrf || "";
  if (!url) return;
  var picked = null;
  var placeTarget = null;
  var drag = null;

  function blocks() {
    return Array.prototype.slice.call(document.querySelectorAll(".q-block[data-public-id]"));
  }

  function csrfHeaders() {
    return { "Content-Type": "application/json", "X-CSRFToken": csrf };
  }

  function post(body) {
    var request = fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: csrfHeaders(),
      body: JSON.stringify(body),
    }).then(function (res) { return res.json(); });
    if (window.PePrintReady && (body.action === "move" || body.action === "place")) {
      return window.PePrintReady.track(request, function (d) { return !!(d && d.ok); });
    }
    return request;
  }

  function syncParent(ids) {
    if (!ids || !window.parent || window.parent === window) return;
    try {
      var ta = window.parent.document.getElementById("print-exam-ids");
      if (window.parent.peSyncIds) window.parent.peSyncIds(ids);
      else if (ta) ta.value = ids.join("\n");
    } catch (err) {}
  }

  function toolsFor(block) {
    var bar = block.querySelector(".pe-q-tools");
    if (bar) return bar;
    bar = document.createElement("div");
    bar.className = "pe-q-tools";
    [
      ["up", "Yukarı"],
      ["down", "Aşağı"],
      ["nudge-up", "Kaydır ↑"],
      ["nudge-down", "Kaydır ↓"],
    ].forEach(function (pair) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.setAttribute("data-act", pair[0]);
      btn.textContent = pair[1];
      bar.appendChild(btn);
    });
    block.appendChild(bar);
    return bar;
  }

  function placeTools(block, bar) {
    bar.classList.remove("is-inside");
    var clip = block.closest(".booklet-col") || block.closest(".sheet");
    if (!clip) return;
    var need = (bar.offsetHeight || 22) + 2;
    var blockTop = block.getBoundingClientRect().top;
    var clipTop = clip.getBoundingClientRect().top;
    if (blockTop - need < clipTop) bar.classList.add("is-inside");
  }

  function clearPlaceMarks() {
    blocks().forEach(function (el) {
      el.classList.remove("is-drop", "is-drop-before", "is-drop-after", "is-place-target");
    });
    placeTarget = null;
  }

  function placeBar(block) {
    var bar = block.querySelector(".pe-q-place");
    if (bar) return bar;
    bar = document.createElement("div");
    bar.className = "pe-q-place";
    [
      ["before", "Üstüne koy"],
      ["after", "Altına koy"],
    ].forEach(function (pair) {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.setAttribute("data-place", pair[0]);
      btn.textContent = pair[1];
      bar.appendChild(btn);
    });
    block.appendChild(bar);
    return bar;
  }

  function pick(block) {
    blocks().forEach(function (el) { el.classList.remove("is-picked"); });
    clearPlaceMarks();
    picked = block;
    if (!block) return;
    block.classList.add("is-picked");
    placeTools(block, toolsFor(block));
  }

  function offerPlace(block) {
    if (!picked || !block || block === picked) return;
    if (picked.getAttribute("data-subject-slug") !== block.getAttribute("data-subject-slug")) {
      window.alert("Sorular yalnızca aynı ders içinde taşınır.");
      return;
    }
    clearPlaceMarks();
    placeTarget = block;
    block.classList.add("is-place-target");
    placeBar(block);
  }

  function dropPlace(target, clientY) {
    var rect = target.getBoundingClientRect();
    return clientY < rect.top + rect.height / 2 ? "before" : "after";
  }

  function markDrop(target, place) {
    blocks().forEach(function (el) {
      el.classList.remove("is-drop", "is-drop-before", "is-drop-after");
    });
    if (!target) return;
    target.classList.add("is-drop", place === "after" ? "is-drop-after" : "is-drop-before");
  }

  function nudgeOf(block) {
    var raw = block.getAttribute("data-nudge") || "0";
    var mm = parseFloat(raw);
    return isNaN(mm) ? 0 : mm;
  }

  function applyNudge(block, mm) {
    block.setAttribute("data-nudge", String(mm));
    block.style.setProperty("--q-nudge", mm + "mm");
    window.dispatchEvent(new Event("beforeprint"));
  }

  function move(block, delta) {
    post({
      action: "move",
      booklet_kind: kind,
      public_id: block.getAttribute("data-public-id"),
      delta: delta,
    }).then(function (data) {
      if (!data || !data.ok) {
        window.alert((data && data.error) || "Soru yeri değişmedi.");
        return;
      }
      syncParent(data.a_ids);
      window.location.reload();
    }).catch(function () {
      window.alert("Soru yeri değişmedi.");
    });
  }

  function place(block, target, where) {
    if (!block || !target || block === target) return;
    if (block.getAttribute("data-subject-slug") !== target.getAttribute("data-subject-slug")) {
      window.alert("Sorular yalnızca aynı ders içinde taşınır.");
      return;
    }
    post({
      action: "place",
      booklet_kind: kind,
      public_id: block.getAttribute("data-public-id"),
      target_id: target.getAttribute("data-public-id"),
      place: where === "after" ? "after" : "before",
    }).then(function (data) {
      if (!data || !data.ok) {
        window.alert((data && data.error) || "Soru yeri değişmedi.");
        return;
      }
      syncParent(data.a_ids);
      window.location.reload();
    }).catch(function () {
      window.alert("Soru yeri değişmedi.");
    });
  }

  function nudge(block, step) {
    var next = Math.round((nudgeOf(block) + step) * 10) / 10;
    post({
      action: "nudge",
      booklet_kind: kind,
      public_id: block.getAttribute("data-public-id"),
      dy_mm: next,
    }).then(function (data) {
      if (!data || !data.ok) {
        window.alert((data && data.error) || "Kaydırma kaydedilemedi.");
        return;
      }
      applyNudge(block, data.dy_mm || 0);
    }).catch(function () {
      window.alert("Kaydırma kaydedilemedi.");
    });
  }

  document.addEventListener("click", function (e) {
    var placeBtn = e.target.closest(".pe-q-place button");
    if (placeBtn) {
      e.preventDefault();
      e.stopPropagation();
      var target = placeBtn.closest(".q-block");
      if (picked && target) place(picked, target, placeBtn.getAttribute("data-place"));
      return;
    }
    var btn = e.target.closest(".pe-q-tools button");
    if (btn) {
      e.preventDefault();
      e.stopPropagation();
      var block = btn.closest(".q-block");
      var act = btn.getAttribute("data-act");
      if (act === "up") move(block, -1);
      if (act === "down") move(block, 1);
      if (act === "nudge-up") nudge(block, -1);
      if (act === "nudge-down") nudge(block, 1);
      return;
    }
    if (e.target.closest(".pe-float, .pe-q-tools, .pe-q-place, .q-image, img, button, a")) return;
    var block = e.target.closest(".q-block");
    if (!block) {
      pick(null);
      return;
    }
    if (picked && block !== picked) {
      offerPlace(block);
      return;
    }
    pick(block);
  });

  window.addEventListener("resize", function () {
    if (!picked) return;
    var bar = picked.querySelector(".pe-q-tools");
    if (bar) placeTools(picked, bar);
  });

  document.addEventListener("pointerdown", function (e) {
    if (e.button !== 0) return;
    if (e.target.closest(".pe-float, .pe-q-tools, .pe-q-place, .q-image, img, button, a")) return;
    var block = e.target.closest(".q-block");
    if (!block) return;
    drag = { block: block, x: e.clientX, y: e.clientY, moved: false };
  });

  document.addEventListener("pointermove", function (e) {
    if (!drag) return;
    if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) < 8) return;
    drag.moved = true;
    var over = document.elementFromPoint(e.clientX, e.clientY);
    var target = over && over.closest ? over.closest(".q-block") : null;
    if (target === drag.block) target = null;
    markDrop(target, target ? dropPlace(target, e.clientY) : "before");
  });

  document.addEventListener("pointerup", function (e) {
    if (!drag) return;
    var block = drag.block;
    var moved = drag.moved;
    drag = null;
    blocks().forEach(function (el) { el.classList.remove("is-drop", "is-drop-before", "is-drop-after"); });
    if (!moved) return;
    var over = document.elementFromPoint(e.clientX, e.clientY);
    var target = over && over.closest ? over.closest(".q-block") : null;
    if (target && target !== block) place(block, target, dropPlace(target, e.clientY));
  });
})();
