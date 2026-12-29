(function () {
  var bootEl =
    document.getElementById("pe-float-bootstrap") ||
    document.getElementById("pe-image-edit-bootstrap");
  if (!bootEl || !window.fabric) return;
  var boot = {};
  try {
    boot = JSON.parse(bootEl.textContent || "{}");
  } catch (err) {
    return;
  }

  var modal = null;
  var canvas = null;
  var base = null;
  var tool = "select";
  var color = "#111111";
  var fill = "";
  var strokeW = 2;
  var dashed = false;
  var history = [];
  var histLock = false;
  var drawingShape = null;
  var shapeStart = null;
  var target = null;
  var launch = null;

  function $(sel, root) {
    return (root || document).querySelector(sel);
  }

  function ensureUi() {
    if (modal) return;
    launch = document.createElement("button");
    launch.type = "button";
    launch.className = "pe-edit-launch";
    launch.textContent = "Görseli Düzenle";
    document.body.appendChild(launch);

    modal = document.createElement("div");
    modal.className = "pe-edit-modal";
    modal.innerHTML =
      '<div class="pe-edit-dialog" role="dialog" aria-label="Görseli Düzenle">' +
      '<div class="pe-edit-head"><span>Görseli düzenle</span><button type="button" class="pe-edit-x" aria-label="Kapat">×</button></div>' +
      '<div class="pe-edit-tools">' +
      '<button type="button" data-tool="erase">Silgi</button>' +
      '<button type="button" data-tool="pen">Kalem</button>' +
      '<button type="button" data-tool="select" class="is-on">Seç</button>' +
      '<button type="button" data-tool="text">Yazı</button>' +
      '<button type="button" data-tool="formula">Formül</button>' +
      '<div class="pe-edit-menu" data-menu="shape"><button type="button">Şekil ▾</button><div class="pe-edit-drop">' +
      '<button type="button" data-tool="line">Çizgi</button>' +
      '<button type="button" data-tool="arrow">Ok</button>' +
      '<button type="button" data-tool="rect">Dikdörtgen</button>' +
      '<button type="button" data-tool="circle">Daire</button>' +
      '<button type="button" data-tool="triangle">Üçgen</button>' +
      '<button type="button" data-tool="righttri">Dik üçgen</button>' +
      '<button type="button" data-tool="quad">Dörtgen</button>' +
      "</div></div>" +
      '<div class="pe-edit-menu" data-menu="geo"><button type="button">Geometri ▾</button><div class="pe-edit-drop">' +
      '<button type="button" data-tool="angle">Açı</button>' +
      '<button type="button" data-tool="ruler">Cetvel</button>' +
      '<button type="button" data-stamp="∠">∠ açı</button>' +
      '<button type="button" data-stamp="°">° derece</button>' +
      '<button type="button" data-stamp="⊥">⊥ dik</button>' +
      '<button type="button" data-stamp="∥">∥ paralel</button>' +
      "</div></div>" +
      '<div class="pe-edit-menu" data-menu="stamp"><button type="button">Damga ▾</button><div class="pe-edit-drop">' +
      '<button type="button" data-stamp="?">?</button>' +
      '<button type="button" data-stamp="✓">✓</button>' +
      '<button type="button" data-stamp="✗">✗</button>' +
      '<button type="button" data-stamp="★">★</button>' +
      "</div></div>" +
      '<div class="pe-edit-formula"><input type="text" placeholder="1/2 veya x^2"><button type="button" data-act="formula-add">Ekle</button></div>' +
      "</div>" +
      '<div class="pe-edit-sub">' +
      '<button type="button" data-act="whiten" title="Fotoğraf gölgesini ve gri kâğıt tonunu temizleyip beyaz zemine çevirir">Zemini beyazlat</button>' +
      '<button type="button" data-act="watermark">Filigran sil</button>' +
      '<button type="button" data-act="rotate">Döndür</button>' +
      '<button type="button" data-act="crop">Boşlukları kes</button>' +
      '<button type="button" class="pe-edit-undo" data-act="undo">Geri al</button>' +
      "</div>" +
      '<div class="pe-edit-props">' +
      "<span>Nesneler</span>" +
      '<button type="button" class="pe-edit-swatch is-on" data-color="#111111" style="background:#111"></button>' +
      '<button type="button" class="pe-edit-swatch" data-color="#d32f2f" style="background:#d32f2f"></button>' +
      '<button type="button" class="pe-edit-swatch" data-color="#1e5aa8" style="background:#1e5aa8"></button>' +
      '<input type="color" data-act="custom-color" value="#111111" title="Özel renk">' +
      '<button type="button" class="pe-edit-fill-none is-on" data-fill="">yok</button>' +
      '<button type="button" class="pe-edit-swatch" data-fill="#fff3b0" style="background:#fff3b0"></button>' +
      '<button type="button" class="pe-edit-swatch" data-fill="#d6e8ff" style="background:#d6e8ff"></button>' +
      '<button type="button" class="pe-edit-swatch" data-fill="#e7e7e7" style="background:#e7e7e7"></button>' +
      '<button type="button" class="pe-edit-swatch" data-fill="#f8d7e6" style="background:#f8d7e6"></button>' +
      '<button type="button" data-width="2" class="is-on">İnce</button>' +
      '<button type="button" data-width="4">Orta</button>' +
      '<button type="button" data-width="7">Kalın</button>' +
      '<button type="button" data-dash="0" class="is-on">Düz</button>' +
      '<button type="button" data-dash="1">Kesikli</button>' +
      "</div>" +
      '<div class="pe-edit-stage"><canvas id="pe-edit-canvas"></canvas></div>' +
      '<div class="pe-edit-foot"><button type="button" class="pe-edit-cancel">Vazgeç</button><button type="button" class="pe-edit-save">Kaydet</button></div>' +
      "</div>";
    document.body.appendChild(modal);

    modal.addEventListener("click", onModalClick);
    $(".pe-edit-x", modal).addEventListener("click", close);
    $(".pe-edit-cancel", modal).addEventListener("click", close);
    $(".pe-edit-save", modal).addEventListener("click", save);
    launch.addEventListener("click", function () {
      if (target) openTarget(target);
    });
  }

  function setTool(next) {
    tool = next || "select";
    modal.querySelectorAll("[data-tool]").forEach(function (btn) {
      btn.classList.toggle("is-on", btn.getAttribute("data-tool") === tool);
    });
    $(".pe-edit-formula", modal).classList.toggle("is-on", tool === "formula");
    modal.querySelectorAll(".pe-edit-menu").forEach(function (m) {
      m.classList.remove("is-open");
    });
    if (!canvas) return;
    canvas.isDrawingMode = tool === "pen" || tool === "erase";
    canvas.selection = tool === "select";
    canvas.forEachObject(function (obj) {
      obj.selectable = tool === "select";
      obj.evented = tool === "select";
    });
    if (tool === "pen" || tool === "erase") {
      canvas.freeDrawingBrush = new fabric.PencilBrush(canvas);
      canvas.freeDrawingBrush.color = tool === "erase" ? "#ffffff" : color;
      canvas.freeDrawingBrush.width = tool === "erase" ? Math.max(12, strokeW * 4) : strokeW;
    }
    canvas.defaultCursor = tool === "select" ? "default" : "crosshair";
    canvas.discardActiveObject();
    canvas.requestRenderAll();
  }

  function strokeOpts() {
    return {
      stroke: color,
      strokeWidth: strokeW,
      strokeDashArray: dashed ? [8, 6] : null,
      fill: fill || "transparent",
    };
  }

  function baseSnapshot() {
    if (!base) return "";
    try {
      var el = base.getElement();
      var c = document.createElement("canvas");
      c.width = base.width;
      c.height = base.height;
      c.getContext("2d").drawImage(el, 0, 0);
      return c.toDataURL("image/png");
    } catch (err) {
      return "";
    }
  }

  function pushHistory() {
    if (!canvas || histLock) return;
    history.push({
      json: canvas.toJSON(["peRole"]),
      w: canvas.getWidth(),
      h: canvas.getHeight(),
      baseSrc: baseSnapshot(),
    });
    if (history.length > 40) history.shift();
  }

  function undo() {
    if (!canvas || history.length < 2) return;
    history.pop();
    var prev = history[history.length - 1];
    histLock = true;
    canvas.setWidth(prev.w);
    canvas.setHeight(prev.h);
    canvas.loadFromJSON(prev.json, function () {
      canvas.forEachObject(function (obj) {
        if (obj.peRole === "base") base = obj;
        obj.selectable = tool === "select" && obj.peRole !== "base";
        obj.evented = tool === "select" && obj.peRole !== "base";
      });
      if (prev.baseSrc && base) {
        var img = new Image();
        img.onload = function () {
          base.setElement(img);
          base.dirty = true;
          canvas.requestRenderAll();
          histLock = false;
        };
        img.src = prev.baseSrc;
      } else {
        if (base) base.dirty = true;
        canvas.requestRenderAll();
        histLock = false;
      }
    });
  }

  function addStamp(text) {
    if (!canvas) return;
    var t = new fabric.Text(text, {
      left: canvas.getWidth() / 2,
      top: canvas.getHeight() / 2,
      originX: "center",
      originY: "center",
      fontSize: 42,
      fill: color,
      fontFamily: "Arial, sans-serif",
      peRole: "draw",
    });
    canvas.add(t);
    canvas.setActiveObject(t);
    setTool("select");
    pushHistory();
  }

  function addTextAt(x, y) {
    var value = window.prompt("Yazı", "Metin");
    if (!value) return;
    var t = new fabric.IText(value, {
      left: x,
      top: y,
      fill: color,
      fontSize: 28,
      fontFamily: "Times New Roman, Times, serif",
      peRole: "draw",
    });
    canvas.add(t);
    canvas.setActiveObject(t);
    setTool("select");
    pushHistory();
  }

  function addFormula() {
    var input = $(".pe-edit-formula input", modal);
    var raw = (input && input.value ? input.value : "").trim();
    if (!raw) raw = window.prompt("Formül", "1/2") || "";
    raw = raw.trim();
    if (!raw || !canvas) return;
    var group = formulaGroup(raw);
    group.set({
      left: canvas.getWidth() / 2,
      top: canvas.getHeight() / 2,
      originX: "center",
      originY: "center",
      peRole: "draw",
    });
    canvas.add(group);
    canvas.setActiveObject(group);
    setTool("select");
    pushHistory();
  }

  function formulaGroup(raw) {
    var frac = raw.match(/^\\frac\{([^}]+)\}\{([^}]+)\}$/) || raw.match(/^([^/]+)\/([^/]+)$/);
    if (frac) {
      var num = new fabric.Text(frac[1], { fontSize: 26, fill: color, originX: "center", fontFamily: "Times New Roman, Times, serif" });
      var den = new fabric.Text(frac[2], { fontSize: 26, fill: color, originX: "center", top: 30, fontFamily: "Times New Roman, Times, serif" });
      var bar = new fabric.Line([-22, 26, 22, 26], { stroke: color, strokeWidth: 2 });
      return new fabric.Group([num, bar, den]);
    }
    var pretty = raw.replace(/\^2/g, "²").replace(/\^3/g, "³");
    if (window.katex && window.katex.renderToString) {
      try {
        pretty = window.katex.renderToString(raw, { throwOnError: false, output: "mathml" })
          .replace(/<[^>]+>/g, "")
          .replace(/&nbsp;/g, " ")
          .trim() || pretty;
      } catch (err) {}
    }
    return new fabric.Text(pretty, {
      fontSize: 30,
      fill: color,
      fontFamily: "Times New Roman, Times, serif",
    });
  }

  function makeShape(kind, x1, y1, x2, y2) {
    var left = Math.min(x1, x2);
    var top = Math.min(y1, y2);
    var w = Math.max(8, Math.abs(x2 - x1));
    var h = Math.max(8, Math.abs(y2 - y1));
    var opt = strokeOpts();
    opt.peRole = "draw";
    if (kind === "line" || kind === "arrow" || kind === "ruler") {
      var line = new fabric.Line([x1, y1, x2, y2], opt);
      if (kind !== "arrow" && kind !== "ruler") return line;
      var objs = [line];
      if (kind === "arrow") {
        var ang = Math.atan2(y2 - y1, x2 - x1);
        objs.push(
          new fabric.Triangle({
            left: x2,
            top: y2,
            originX: "center",
            originY: "center",
            width: 14,
            height: 16,
            fill: color,
            angle: (ang * 180) / Math.PI + 90,
            peRole: "draw",
          })
        );
      } else {
        for (var i = 0; i <= 8; i++) {
          var t = i / 8;
          var px = x1 + (x2 - x1) * t;
          var py = y1 + (y2 - y1) * t;
          var nx = -(y2 - y1);
          var ny = x2 - x1;
          var len = Math.sqrt(nx * nx + ny * ny) || 1;
          var tick = i % 4 === 0 ? 10 : 6;
          objs.push(
            new fabric.Line(
              [px, py, px + (nx / len) * tick, py + (ny / len) * tick],
              { stroke: color, strokeWidth: 1, peRole: "draw" }
            )
          );
        }
      }
      return new fabric.Group(objs, { peRole: "draw" });
    }
    if (kind === "rect") return new fabric.Rect(Object.assign({ left: left, top: top, width: w, height: h }, opt));
    if (kind === "circle") {
      return new fabric.Ellipse(Object.assign({ left: left, top: top, rx: w / 2, ry: h / 2 }, opt));
    }
    if (kind === "triangle") {
      return new fabric.Triangle(Object.assign({ left: left, top: top, width: w, height: h }, opt));
    }
    if (kind === "righttri") {
      return new fabric.Polygon(
        [
          { x: 0, y: h },
          { x: 0, y: 0 },
          { x: w, y: h },
        ],
        Object.assign({ left: left, top: top }, opt)
      );
    }
    if (kind === "quad") {
      return new fabric.Polygon(
        [
          { x: w * 0.18, y: 0 },
          { x: w, y: h * 0.12 },
          { x: w * 0.82, y: h },
          { x: 0, y: h * 0.86 },
        ],
        Object.assign({ left: left, top: top }, opt)
      );
    }
    if (kind === "angle") {
      var a = new fabric.Line([x1, y2, x1, y1], opt);
      var b = new fabric.Line([x1, y2, x2, y2], opt);
      var arc = new fabric.Circle({
        left: x1,
        top: y2,
        radius: Math.min(28, Math.max(w, h) / 4),
        startAngle: 0,
        endAngle: 90,
        fill: "transparent",
        stroke: color,
        strokeWidth: strokeW,
        originX: "center",
        originY: "center",
        peRole: "draw",
      });
      return new fabric.Group([a, b, arc], { peRole: "draw" });
    }
    return null;
  }

  function bindCanvas() {
    canvas.on("mouse:down", function (opt) {
      if (tool === "text") {
        var p = canvas.getPointer(opt.e);
        addTextAt(p.x, p.y);
        return;
      }
      var shapeTools = {
        line: 1, arrow: 1, rect: 1, circle: 1, triangle: 1, righttri: 1, quad: 1, angle: 1, ruler: 1,
      };
      if (!shapeTools[tool]) return;
      var pt = canvas.getPointer(opt.e);
      shapeStart = pt;
      drawingShape = makeShape(tool, pt.x, pt.y, pt.x + 8, pt.y + 8);
      if (drawingShape) {
        drawingShape.set({ selectable: false, evented: false });
        canvas.add(drawingShape);
      }
    });
    canvas.on("mouse:move", function (opt) {
      if (!drawingShape || !shapeStart) return;
      var pt = canvas.getPointer(opt.e);
      canvas.remove(drawingShape);
      drawingShape = makeShape(tool, shapeStart.x, shapeStart.y, pt.x, pt.y);
      if (drawingShape) {
        drawingShape.set({ selectable: false, evented: false });
        canvas.add(drawingShape);
        canvas.requestRenderAll();
      }
    });
    canvas.on("mouse:up", function () {
      if (!drawingShape) return;
      drawingShape.set({ selectable: true, evented: true });
      drawingShape = null;
      shapeStart = null;
      setTool("select");
      pushHistory();
    });
    canvas.on("path:created", function (ev) {
      if (tool === "erase" && ev.path) {
        ev.path.set({
          stroke: "#ffffff",
          globalCompositeOperation: "destination-out",
        });
      }
      if (ev.path) ev.path.peRole = "draw";
      pushHistory();
    });
    canvas.on("object:modified", function () {
      pushHistory();
    });
  }

  function loadImage(src) {
    return new Promise(function (resolve, reject) {
      fabric.Image.fromURL(
        src,
        function (img) {
          if (!img) reject(new Error("load"));
          else resolve(img);
        },
        { crossOrigin: "anonymous" }
      );
    });
  }

  function fitCanvas(img) {
    var maxSide = 2200;
    var nw = img.width || 800;
    var nh = img.height || 600;
    var scale = Math.min(1, maxSide / Math.max(nw, nh));
    var w = Math.max(1, Math.round(nw * scale));
    var h = Math.max(1, Math.round(nh * scale));
    canvas.setWidth(w);
    canvas.setHeight(h);
    img.set({
      left: 0,
      top: 0,
      scaleX: w / nw,
      scaleY: h / nh,
      selectable: false,
      evented: false,
      peRole: "base",
    });
    canvas.add(img);
    canvas.sendToBack(img);
    base = img;
    var stage = $(".pe-edit-stage", modal);
    var maxW = Math.max(280, stage.clientWidth - 32);
    var maxH = Math.max(220, stage.clientHeight - 32);
    var view = Math.min(1, maxW / w, maxH / h);
    canvas.setDimensions({ width: w * view, height: h * view }, { cssOnly: true });
  }

  function openTarget(info) {
    ensureUi();
    target = info;
    modal.classList.add("is-open");
    launch.classList.remove("is-on");
    history = [];
    if (canvas) {
      canvas.dispose();
      canvas = null;
    }
    canvas = new fabric.Canvas("pe-edit-canvas", {
      preserveObjectStacking: true,
      backgroundColor: "rgba(0,0,0,0)",
    });
    bindCanvas();
    loadImage(info.src)
      .then(function (img) {
        fitCanvas(img);
        setTool("select");
        pushHistory();
      })
      .catch(function () {
        window.alert("Görsel açılamadı.");
        close();
      });
  }

  function close() {
    if (modal) modal.classList.remove("is-open");
    if (canvas) {
      canvas.dispose();
      canvas = null;
    }
  }

  function flattenPng() {
    canvas.discardActiveObject();
    canvas.requestRenderAll();
    return canvas.toDataURL({ format: "png", multiplier: 1 });
  }

  function dataUrlToBlob(url) {
    var parts = url.split(",");
    var bin = atob(parts[1]);
    var arr = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return new Blob([arr], { type: "image/png" });
  }

  function save() {
    if (!canvas || !target) return;
    var blob = dataUrlToBlob(flattenPng());
    var fd = new FormData();
    fd.append("image", blob, "duzenlenen.png");
    var req;
    if (target.questionSaveUrl) {
      fd.append("field", target.imageField || "image");
      req = fetch(target.questionSaveUrl, {
        method: "POST",
        headers: { "X-CSRFToken": boot.csrf },
        body: fd,
      });
    } else if (target.localFileSel) {
      var localInput = document.querySelector(target.localFileSel);
      if (localInput && window.DataTransfer) {
        var localFile = new File([blob], "duzenlenen.png", { type: "image/png" });
        var dt = new DataTransfer();
        dt.items.add(localFile);
        localInput.files = dt.files;
      }
      if (target.imgEl) {
        target.imgEl.hidden = false;
        target.imgEl.src = URL.createObjectURL(blob);
      }
      if (typeof target.onSaved === "function") target.onSaved({ ok: true });
      close();
      return;
    } else if (target.floatId) {
      var url = String(boot.replaceUrl || "").replace("/0/", "/" + target.floatId + "/");
      if (target.keepBox) {
        fd.append("x_mm", target.keepBox.x);
        fd.append("y_mm", target.keepBox.y);
        fd.append("w_mm", target.keepBox.w);
        fd.append("h_mm", target.keepBox.h);
      }
      req = fetch(url, { method: "POST", headers: { "X-CSRFToken": boot.csrf }, body: fd });
    } else {
      fd.append("page_key", target.pageKey);
      fd.append("booklet_kind", boot.kind || "A");
      fd.append("x_mm", target.box.x);
      fd.append("y_mm", target.box.y);
      fd.append("w_mm", target.box.w);
      fd.append("h_mm", target.box.h);
      req = fetch(boot.uploadUrl, { method: "POST", headers: { "X-CSRFToken": boot.csrf }, body: fd });
    }
    req
      .then(function (res) {
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          window.alert((data && data.error) || "Kaydedilemedi.");
          return;
        }
        if (target.questionSaveUrl && target.imgEl) {
          target.imgEl.hidden = false;
          target.imgEl.src = (data.url || target.imgEl.src) + "?t=" + Date.now();
          var savedInput = document.querySelector(
            'input[name="' + (target.imageField || "image") + '"]'
          );
          if (savedInput) savedInput.value = "";
          if (typeof target.onSaved === "function") target.onSaved(data);
          if (target.hideKey && boot.hideUrl) {
            fetch(boot.hideUrl, {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": boot.csrf,
              },
              body: JSON.stringify({ key: target.hideKey, show: true }),
            });
          }
        } else if (target.floatId && target.imgEl) {
          target.imgEl.src = data.image.url + "?t=" + Date.now();
          if (target.floatEl && data.image) {
            target.floatEl.style.left = data.image.x_mm + "mm";
            target.floatEl.style.top = data.image.y_mm + "mm";
            target.floatEl.style.width = data.image.w_mm + "mm";
            target.floatEl.style.height = data.image.h_mm + "mm";
          }
        } else if (window.PeFloat && target.sheet) {
          window.PeFloat.mount(target.sheet, data.image);
          if (target.imgEl) target.imgEl.style.visibility = "hidden";
          if (target.hideKey) {
            fetch(boot.hideUrl, {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": boot.csrf,
              },
              body: JSON.stringify({ key: target.hideKey }),
            });
          }
        }
        close();
      })
      .catch(function () {
        window.alert("Kaydedilemedi.");
      });
  }

  function whitenCanvas(src) {
    var w = src.width;
    var h = src.height;
    if (w < 8 || h < 8) return src;
    var sw = Math.max(24, Math.min(180, Math.round(w / 6)));
    var sh = Math.max(24, Math.min(180, Math.round(h / 6)));
    var small = document.createElement("canvas");
    small.width = sw;
    small.height = sh;
    var sctx = small.getContext("2d");
    sctx.drawImage(src, 0, 0, sw, sh);
    var simg = sctx.getImageData(0, 0, sw, sh);
    var sd = simg.data;
    // 2 geçişli 3x3 maks-filtre: ince yazıları silip yerel kâğıt aydınlığını izler.
    for (var pass = 0; pass < 2; pass++) {
      var copy = new Uint8ClampedArray(sd);
      for (var y = 0; y < sh; y++) {
        var y0 = Math.max(0, y - 1);
        var y1 = Math.min(sh - 1, y + 1);
        for (var x = 0; x < sw; x++) {
          var x0 = Math.max(0, x - 1);
          var x1 = Math.min(sw - 1, x + 1);
          var mr = 0, mg = 0, mb = 0;
          for (var ny = y0; ny <= y1; ny++) {
            for (var nx = x0; nx <= x1; nx++) {
              var k = (ny * sw + nx) * 4;
              if (copy[k] > mr) mr = copy[k];
              if (copy[k + 1] > mg) mg = copy[k + 1];
              if (copy[k + 2] > mb) mb = copy[k + 2];
            }
          }
          var o = (y * sw + x) * 4;
          sd[o] = mr;
          sd[o + 1] = mg;
          sd[o + 2] = mb;
        }
      }
    }
    sctx.putImageData(simg, 0, 0);

    var blurC = document.createElement("canvas");
    blurC.width = sw;
    blurC.height = sh;
    var bctx = blurC.getContext("2d");
    bctx.filter = "blur(5px)";
    bctx.drawImage(small, 0, 0);

    var bgC = document.createElement("canvas");
    bgC.width = w;
    bgC.height = h;
    var bgCtx = bgC.getContext("2d");
    bgCtx.drawImage(blurC, 0, 0, w, h);
    var bg = bgCtx.getImageData(0, 0, w, h).data;

    var out = document.createElement("canvas");
    out.width = w;
    out.height = h;
    var octx = out.getContext("2d");
    octx.drawImage(src, 0, 0);
    var oimg = octx.getImageData(0, 0, w, h);
    var d = oimg.data;
    var scale = 255 / (238 - 18);
    for (var i = 0; i < d.length; i += 4) {
      if (d[i + 3] < 10) continue;
      for (var ch = 0; ch < 3; ch++) {
        var bval = bg[i + ch] < 45 ? 45 : bg[i + ch];
        var ratio = (d[i + ch] / bval) * 255;
        var v = (ratio - 18) * scale;
        d[i + ch] = v <= 0 ? 0 : v >= 255 ? 255 : v;
      }
    }
    octx.putImageData(oimg, 0, 0);
    return out;
  }

  function whitenBackground() {
    if (!base) return;
    var el = base.getElement();
    var c = document.createElement("canvas");
    c.width = base.width;
    c.height = base.height;
    c.getContext("2d").drawImage(el, 0, 0);
    var cleaned = whitenCanvas(c);
    base.setElement(cleaned);
    base.dirty = true;
    canvas.requestRenderAll();
    pushHistory();
  }

  function watermark() {
    if (!base) return;
    var el = base.getElement();
    var c = document.createElement("canvas");
    c.width = base.width;
    c.height = base.height;
    var ctx = c.getContext("2d");
    ctx.drawImage(el, 0, 0);
    var img = ctx.getImageData(0, 0, c.width, c.height);
    var d = img.data;
    for (var i = 0; i < d.length; i += 4) {
      var r = d[i], g = d[i + 1], b = d[i + 2], a = d[i + 3];
      var max = Math.max(r, g, b);
      var min = Math.min(r, g, b);
      var lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      if (a < 20 || lum > 208 || (lum > 176 && max - min < 28)) {
        d[i] = 255;
        d[i + 1] = 255;
        d[i + 2] = 255;
        d[i + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    base.setElement(c);
    base.dirty = true;
    canvas.requestRenderAll();
    pushHistory();
  }

  function rotate90() {
    if (!canvas || !base) return;
    var w = canvas.getWidth();
    var h = canvas.getHeight();
    var src = document.createElement("canvas");
    src.width = w;
    src.height = h;
    var sctx = src.getContext("2d");
    sctx.drawImage(canvas.lowerCanvasEl, 0, 0);
    var out = document.createElement("canvas");
    out.width = h;
    out.height = w;
    var octx = out.getContext("2d");
    octx.translate(h, 0);
    octx.rotate(Math.PI / 2);
    octx.drawImage(src, 0, 0);
    histLock = true;
    canvas.clear();
    canvas.setWidth(h);
    canvas.setHeight(w);
    fabric.Image.fromURL(out.toDataURL("image/png"), function (img) {
      fitCanvas(img);
      setTool("select");
      histLock = false;
      pushHistory();
    });
  }

  function cropWhitespace() {
    if (!canvas) return;
    var w = canvas.getWidth();
    var h = canvas.getHeight();
    var tmp = document.createElement("canvas");
    tmp.width = w;
    tmp.height = h;
    var ctx = tmp.getContext("2d");
    ctx.drawImage(canvas.lowerCanvasEl, 0, 0);
    var data = ctx.getImageData(0, 0, w, h).data;
    var minX = w, minY = h, maxX = 0, maxY = 0;
    for (var y = 0; y < h; y++) {
      for (var x = 0; x < w; x++) {
        var i = (y * w + x) * 4;
        var a = data[i + 3];
        var lum = 0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2];
        if (a > 16 && lum < 250) {
          if (x < minX) minX = x;
          if (y < minY) minY = y;
          if (x > maxX) maxX = x;
          if (y > maxY) maxY = y;
        }
      }
    }
    if (maxX <= minX || maxY <= minY) return;
    var cw = maxX - minX + 1;
    var ch = maxY - minY + 1;
    var cut = document.createElement("canvas");
    cut.width = cw;
    cut.height = ch;
    cut.getContext("2d").drawImage(tmp, minX, minY, cw, ch, 0, 0, cw, ch);
    histLock = true;
    canvas.clear();
    fabric.Image.fromURL(cut.toDataURL("image/png"), function (img) {
      fitCanvas(img);
      setTool("select");
      histLock = false;
      pushHistory();
    });
  }

  function onModalClick(ev) {
    var menuBtn = ev.target.closest(".pe-edit-menu > button");
    if (menuBtn) {
      var menu = menuBtn.parentNode;
      var open = menu.classList.contains("is-open");
      modal.querySelectorAll(".pe-edit-menu").forEach(function (m) {
        m.classList.remove("is-open");
      });
      if (!open) menu.classList.add("is-open");
      return;
    }
    var toolBtn = ev.target.closest("[data-tool]");
    if (toolBtn) {
      setTool(toolBtn.getAttribute("data-tool"));
      return;
    }
    var stamp = ev.target.closest("[data-stamp]");
    if (stamp) {
      addStamp(stamp.getAttribute("data-stamp"));
      return;
    }
    var colorBtn = ev.target.closest("[data-color]");
    if (colorBtn) {
      color = colorBtn.getAttribute("data-color");
      modal.querySelectorAll("[data-color]").forEach(function (b) {
        b.classList.toggle("is-on", b === colorBtn);
      });
      applyActiveStyle();
      return;
    }
    var fillBtn = ev.target.closest("[data-fill]");
    if (fillBtn) {
      fill = fillBtn.getAttribute("data-fill") || "";
      modal.querySelectorAll("[data-fill]").forEach(function (b) {
        b.classList.toggle("is-on", b === fillBtn);
      });
      applyActiveStyle();
      return;
    }
    var widthBtn = ev.target.closest("[data-width]");
    if (widthBtn) {
      strokeW = parseInt(widthBtn.getAttribute("data-width"), 10) || 2;
      modal.querySelectorAll("[data-width]").forEach(function (b) {
        b.classList.toggle("is-on", b === widthBtn);
      });
      applyActiveStyle();
      return;
    }
    var dashBtn = ev.target.closest("[data-dash]");
    if (dashBtn) {
      dashed = dashBtn.getAttribute("data-dash") === "1";
      modal.querySelectorAll("[data-dash]").forEach(function (b) {
        b.classList.toggle("is-on", b === dashBtn);
      });
      applyActiveStyle();
      return;
    }
    var act = ev.target.closest("[data-act]");
    if (!act) return;
    var name = act.getAttribute("data-act");
    if (name === "undo") undo();
    if (name === "whiten") whitenBackground();
    if (name === "watermark") watermark();
    if (name === "rotate") rotate90();
    if (name === "crop") cropWhitespace();
    if (name === "formula-add") addFormula();
    if (name === "custom-color") return;
  }

  function applyActiveStyle() {
    if (!canvas) return;
    var obj = canvas.getActiveObject();
    if (!obj) {
      if (canvas.isDrawingMode && tool === "pen") canvas.freeDrawingBrush.color = color;
      return;
    }
    obj.set({
      stroke: color,
      strokeWidth: strokeW,
      strokeDashArray: dashed ? [8, 6] : null,
    });
    if (obj.type === "i-text" || obj.type === "text") obj.set({ fill: color });
    else if (fill) obj.set({ fill: fill });
    canvas.requestRenderAll();
    pushHistory();
  }

  function sheetBox(img) {
    var sheet = img.closest(".sheet");
    if (!sheet) return null;
    var sr = sheet.getBoundingClientRect();
    var ir = img.getBoundingClientRect();
    return {
      sheet: sheet,
      pageKey: sheet.getAttribute("data-float-page") || "",
      box: {
        x: ((ir.left - sr.left) / Math.max(sr.width, 1)) * 216,
        y: ((ir.top - sr.top) / Math.max(sr.height, 1)) * 303,
        w: (ir.width / Math.max(sr.width, 1)) * 216,
        h: (ir.height / Math.max(sr.height, 1)) * 303,
      },
    };
  }

  function placeLaunch(img) {
    ensureUi();
    var r = img.getBoundingClientRect();
    launch.style.left = Math.max(8, r.left) + "px";
    launch.style.top = Math.max(8, r.top - 28) + "px";
    launch.classList.add("is-on");
  }

  function infoFromImg(img) {
    if (img.classList.contains("pe-q-preview")) {
      var qid = boot.questionId || 0;
      return {
        src: img.src,
        imgEl: img,
        imageField: img.getAttribute("data-image-field") || "image",
        questionSaveUrl: qid ? boot.questionImageUrl || "" : "",
        localFileSel: qid ? "" : img.getAttribute("data-file-input") || "",
      };
    }
    var qidBook = img.getAttribute("data-question-id");
    if (qidBook && boot.questionImageUrlTpl) {
      return {
        src: img.src,
        imgEl: img,
        questionSaveUrl: String(boot.questionImageUrlTpl).replace(
          "/0/",
          "/" + qidBook + "/"
        ),
        imageField: img.getAttribute("data-image-field") || "image",
        hideKey: img.getAttribute("data-edit-key") || "",
      };
    }
    var fl = img.closest(".pe-float");
    if (fl) {
      return {
        src: img.src,
        imgEl: img,
        floatEl: fl,
        floatId: fl.getAttribute("data-float-id"),
        keepBox: {
          x: parseFloat(fl.style.left) || 0,
          y: parseFloat(fl.style.top) || 0,
          w: parseFloat(fl.style.width) || 50,
          h: parseFloat(fl.style.height) || 40,
        },
      };
    }
    var pos = sheetBox(img);
    if (!pos) return null;
    return {
      src: img.src,
      imgEl: img,
      sheet: pos.sheet,
      pageKey: pos.pageKey,
      box: pos.box,
      hideKey: img.getAttribute("data-edit-key") || "",
    };
  }

  function hideStored() {
    var keys = boot.hiddenImages || [];
    keys.forEach(function (key) {
      if (/:(stem2?|opt-[A-D])$/.test(key)) return;
      document.querySelectorAll('[data-edit-key="' + key + '"]').forEach(function (img) {
        img.style.visibility = "hidden";
      });
    });
  }

  document.addEventListener("pointerdown", function (ev) {
    if (ev.target.closest(".pe-edit-modal") || ev.target.closest(".pe-edit-launch")) return;
    var img = ev.target.closest(".sheet img, img.pe-q-preview");
    if (!img || img.closest(".pe-back") || img.closest(".q-sheet .q-image") || img.hidden) {
      if (launch) launch.classList.remove("is-on");
      target = null;
      return;
    }
    var info = infoFromImg(img);
    if (!info) return;
    target = info;
    placeLaunch(img);
  });

  document.addEventListener("change", function (ev) {
    if (ev.target && ev.target.getAttribute("data-act") === "custom-color") {
      color = ev.target.value;
      applyActiveStyle();
    }
  });

  ensureUi();
  hideStored();
  window.PeImageEdit = { open: openTarget, whitenCanvas: whitenCanvas };
})();
