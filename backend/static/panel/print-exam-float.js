(function () {
  var SHEET_W = 216;
  var SHEET_H = 303;
  var MIN_MM = 8;
  var bootEl = document.getElementById("pe-float-bootstrap");
  if (!bootEl) return;
  var boot = {};
  try {
    boot = JSON.parse(bootEl.textContent || "{}");
  } catch (err) {
    return;
  }
  var examId = boot.examId;
  var kind = boot.kind || "A";
  var uploadUrl = boot.uploadUrl;
  var updateTpl = boot.updateUrl || "";
  var deleteTpl = boot.deleteUrl || "";
  var csrf = boot.csrf || "";
  var fileInput = document.getElementById("pe-float-file");
  var addBtn = document.getElementById("pe-float-add");
  var activeSheet = null;
  var selected = null;
  var drag = null;
  var pending = Promise.resolve();

  function sheets() {
    return Array.prototype.slice.call(document.querySelectorAll(".sheet[data-float-page]"));
  }

  function setActive(sheet) {
    if (!sheet) return;
    sheets().forEach(function (el) {
      el.classList.toggle("is-float-active", el === sheet);
    });
    activeSheet = sheet;
  }

  function pickActive() {
    if (activeSheet && document.body.contains(activeSheet)) return activeSheet;
    var list = sheets();
    var best = list[0] || null;
    var bestVis = -1;
    list.forEach(function (el) {
      var r = el.getBoundingClientRect();
      var vis = Math.min(r.bottom, window.innerHeight) - Math.max(r.top, 0);
      if (vis > bestVis) {
        bestVis = vis;
        best = el;
      }
    });
    setActive(best);
    return best;
  }

  function mmPerPx(sheet) {
    var r = sheet.getBoundingClientRect();
    return {
      x: SHEET_W / Math.max(r.width, 1),
      y: SHEET_H / Math.max(r.height, 1),
    };
  }

  function readBox(el) {
    return {
      x: parseFloat(el.style.left) || 0,
      y: parseFloat(el.style.top) || 0,
      w: parseFloat(el.style.width) || MIN_MM,
      h: parseFloat(el.style.height) || MIN_MM,
    };
  }

  function clampBox(box) {
    var w = Math.min(Math.max(box.w, MIN_MM), SHEET_W);
    var h = Math.min(Math.max(box.h, MIN_MM), SHEET_H);
    var x = Math.min(Math.max(box.x, 0), SHEET_W - w);
    var y = Math.min(Math.max(box.y, 0), SHEET_H - h);
    return { x: x, y: y, w: w, h: h };
  }

  function applyBox(el, box) {
    var c = clampBox(box);
    el.style.left = c.x + "mm";
    el.style.top = c.y + "mm";
    el.style.width = c.w + "mm";
    el.style.height = c.h + "mm";
    return c;
  }

  function urlFor(tpl, id) {
    return String(tpl || "").replace("/0/", "/" + id + "/");
  }

  function saveBox(el) {
    var id = el.getAttribute("data-float-id");
    if (!id) return Promise.resolve();
    var box = readBox(el);
    pending = pending.then(function () {
      return fetch(urlFor(updateTpl, id), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrf,
        },
        body: JSON.stringify({
          x_mm: box.x,
          y_mm: box.y,
          w_mm: box.w,
          h_mm: box.h,
        }),
      });
    });
    return pending;
  }

  function placeBar(el) {
    var topMm = parseFloat(el.style.top) || 0;
    el.classList.toggle("is-bar-below", topMm < 11);
  }

  function chrome(el) {
    if (el.querySelector(".pe-float-ui")) return;
    var ui = document.createElement("div");
    ui.className = "pe-float-ui";
    var del = document.createElement("button");
    del.type = "button";
    del.className = "pe-float-del";
    del.setAttribute("aria-label", "Sil");
    del.title = "Sil (Delete)";
    del.textContent = "×";
    ui.appendChild(del);
    var bar = document.createElement("div");
    bar.className = "pe-float-bar";
    var edit = document.createElement("button");
    edit.type = "button";
    edit.className = "pe-float-edit";
    edit.textContent = "Görseli Düzenle";
    bar.appendChild(edit);
    var delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "pe-float-del-btn";
    delBtn.textContent = "Sil";
    bar.appendChild(delBtn);
    ui.appendChild(bar);
    ["nw", "n", "ne", "e", "se", "s", "sw", "w"].forEach(function (dir) {
      var h = document.createElement("span");
      h.className = "pe-float-h";
      h.setAttribute("data-dir", dir);
      ui.appendChild(h);
    });
    el.appendChild(ui);
  }

  function selectFloat(el) {
    if (selected && selected !== el) selected.classList.remove("is-selected");
    selected = el;
    if (el) {
      chrome(el);
      placeBar(el);
      el.classList.add("is-selected");
      var sheet = el.closest(".sheet");
      if (sheet) setActive(sheet);
      document.dispatchEvent(new CustomEvent("pe:clear-qimage"));
    }
  }

  function clearSelect() {
    if (selected) selected.classList.remove("is-selected");
    selected = null;
  }

  function mount(sheet, data) {
    var el = document.createElement("div");
    el.className = "pe-float";
    el.setAttribute("data-float-id", String(data.id));
    var img = document.createElement("img");
    img.src = data.url;
    img.alt = "";
    el.appendChild(img);
    applyBox(el, { x: data.x_mm, y: data.y_mm, w: data.w_mm, h: data.h_mm });
    sheet.appendChild(el);
    selectFloat(el);
    return el;
  }

  function uploadFile(file, sheet) {
    if (!file || !sheet) return;
    var page = sheet.getAttribute("data-float-page");
    var fd = new FormData();
    fd.append("image", file, file.name || "pano.png");
    fd.append("page_key", page);
    fd.append("booklet_kind", kind);
    fetch(uploadUrl, {
      method: "POST",
      headers: { "X-CSRFToken": csrf },
      body: fd,
    })
      .then(function (res) {
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          window.alert((data && data.error) || "Görsel eklenemedi.");
          return;
        }
        mount(sheet, data.image);
      })
      .catch(function () {
        window.alert("Görsel eklenemedi.");
      });
  }

  function removeFloat(el) {
    var id = el.getAttribute("data-float-id");
    if (!id) return;
    fetch(urlFor(deleteTpl, id), {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrf },
    })
      .then(function (res) {
        if (!res.ok) throw new Error("http_" + res.status);
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          window.alert((data && data.error) || "Görsel silinemedi.");
          return;
        }
        if (selected === el) selected = null;
        el.remove();
      })
      .catch(function () {
        window.alert("Görsel silinemedi.");
      });
  }

  sheets().forEach(function (sheet) {
    sheet.querySelectorAll(".pe-float").forEach(chrome);
  });

  document.addEventListener("pe:clear-float", clearSelect);

  document.addEventListener("pointerdown", function (ev) {
    var clickedSheet = ev.target.closest(".sheet[data-float-page]");
    if (clickedSheet) {
      setActive(clickedSheet);
      if (!ev.target.closest(".pe-float")) clearSelect();
    }
    var handle = ev.target.closest(".pe-float-h");
    var del = ev.target.closest(".pe-float-del, .pe-float-del-btn");
    var edit = ev.target.closest(".pe-float-edit");
    var box = ev.target.closest(".pe-float");
    if (del && box) {
      ev.preventDefault();
      ev.stopPropagation();
      removeFloat(box);
      return;
    }
    if (edit && box) {
      ev.preventDefault();
      ev.stopPropagation();
      selectFloat(box);
      var img = box.querySelector("img");
      if (img && window.PeImageEdit) {
        window.PeImageEdit.open({
          src: img.src,
          imgEl: img,
          floatEl: box,
          floatId: box.getAttribute("data-float-id"),
          keepBox: readBox(box),
        });
      }
      return;
    }
    if (!box) return;
    ev.preventDefault();
    selectFloat(box);
    var sheet = box.closest(".sheet");
    if (!sheet) return;
    var start = readBox(box);
    var scale = mmPerPx(sheet);
    drag = {
      el: box,
      sheet: sheet,
      dir: handle ? handle.getAttribute("data-dir") : "",
      startX: ev.clientX,
      startY: ev.clientY,
      box: start,
      aspect: start.w / Math.max(start.h, 0.01),
      scale: scale,
      free: ev.shiftKey,
    };
    box.setPointerCapture(ev.pointerId);
  });

  document.addEventListener("pointermove", function (ev) {
    if (!drag) return;
    var dx = (ev.clientX - drag.startX) * drag.scale.x;
    var dy = (ev.clientY - drag.startY) * drag.scale.y;
    var b = drag.box;
    var next = { x: b.x, y: b.y, w: b.w, h: b.h };
    if (!drag.dir) {
      next.x = b.x + dx;
      next.y = b.y + dy;
    } else {
      var dir = drag.dir;
      var free = drag.free || ev.shiftKey || dir.length === 1;
      if (dir.indexOf("e") >= 0) next.w = b.w + dx;
      if (dir.indexOf("s") >= 0) next.h = b.h + dy;
      if (dir.indexOf("w") >= 0) {
        next.w = b.w - dx;
        next.x = b.x + dx;
      }
      if (dir.indexOf("n") >= 0) {
        next.h = b.h - dy;
        next.y = b.y + dy;
      }
      if (!free && dir.length === 2) {
        if (dir === "se" || dir === "ne") {
          next.h = next.w / drag.aspect;
          if (dir === "ne") next.y = b.y + b.h - next.h;
        } else {
          next.h = next.w / drag.aspect;
          next.x = b.x + b.w - next.w;
          if (dir === "nw") next.y = b.y + b.h - next.h;
        }
      }
    }
    applyBox(drag.el, next);
    placeBar(drag.el);
  });

  document.addEventListener("pointerup", function () {
    if (!drag) return;
    saveBox(drag.el);
    drag = null;
  });

  document.addEventListener("keydown", function (ev) {
    if (!selected) return;
    if (ev.key !== "Delete" && ev.key !== "Backspace") return;
    var tag = (ev.target && ev.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (ev.target && ev.target.isContentEditable) return;
    ev.preventDefault();
    removeFloat(selected);
  });

  if (addBtn && fileInput) {
    addBtn.addEventListener("click", function () {
      pickActive();
      fileInput.value = "";
      fileInput.click();
    });
    fileInput.addEventListener("change", function () {
      var file = fileInput.files && fileInput.files[0];
      uploadFile(file, pickActive());
    });
  }

  document.addEventListener("paste", function (ev) {
    var items = ev.clipboardData && ev.clipboardData.items;
    if (!items) return;
    var file = null;
    for (var i = 0; i < items.length; i++) {
      if (items[i].type && items[i].type.indexOf("image/") === 0) {
        file = items[i].getAsFile();
        break;
      }
    }
    if (!file) return;
    ev.preventDefault();
    uploadFile(file, pickActive());
  });

  pickActive();
  window.peFloatFlush = function () {
    return pending;
  };
  window.PeFloat = {
    mount: mount,
  };
})();
