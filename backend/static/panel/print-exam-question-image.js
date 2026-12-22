(function () {
  var bootEl = document.getElementById("pe-image-edit-bootstrap");
  if (!bootEl) return;
  var boot = {};
  try {
    boot = JSON.parse(bootEl.textContent || "{}");
  } catch (err) {
    return;
  }

  var activeField = "image";

  function media(field) {
    return document.querySelector('.pe-q-media[data-field="' + field + '"]');
  }

  function inputFor(field) {
    var box = media(field);
    return box ? box.querySelector('input[type="file"]') : null;
  }

  function previewFor(field) {
    var box = media(field);
    return box ? box.querySelector("img.pe-q-preview") : null;
  }

  function statusFor(field, text) {
    var el = document.querySelector('.pe-q-status[data-field="' + field + '"]');
    if (el) el.textContent = text || "";
  }

  function assignFile(input, file) {
    if (!input || !file || !window.DataTransfer) return;
    var dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
  }

  function delBtnFor(field) {
    var box = media(field);
    return box ? box.querySelector(".pe-q-del") : null;
  }

  function showPreview(field, src) {
    var img = previewFor(field);
    if (!img) return;
    img.hidden = false;
    img.src = src;
    var delBtn = delBtnFor(field);
    if (delBtn) delBtn.hidden = false;
  }

  function hidePreview(field) {
    var img = previewFor(field);
    if (img) {
      img.hidden = true;
      img.removeAttribute("src");
    }
    var input = inputFor(field);
    if (input) input.value = "";
    var delBtn = delBtnFor(field);
    if (delBtn) delBtn.hidden = true;
  }

  function deleteExisting(field) {
    if (!boot.questionId || !boot.questionImageUrl) {
      hidePreview(field);
      statusFor(field, "Görsel kaldırıldı.");
      return;
    }
    var fd = new FormData();
    fd.append("field", field);
    fd.append("clear", "1");
    statusFor(field, "Siliniyor…");
    fetch(boot.questionImageUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": boot.csrf },
      body: fd,
    })
      .then(function (res) {
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          statusFor(field, (data && data.error) || "Görsel silinemedi.");
          return;
        }
        hidePreview(field);
        statusFor(field, "Görsel silindi.");
      })
      .catch(function () {
        statusFor(field, "Görsel silinemedi.");
      });
  }

  function uploadExisting(field, file) {
    if (!boot.questionId || !boot.questionImageUrl) return Promise.resolve(false);
    var fd = new FormData();
    fd.append("image", file, file.name || "gorsel.png");
    fd.append("field", field);
    statusFor(field, "Kaydediliyor…");
    return fetch(boot.questionImageUrl, {
      method: "POST",
      headers: { "X-CSRFToken": boot.csrf },
      body: fd,
    })
      .then(function (res) {
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.ok) {
          statusFor(field, (data && data.error) || "Kaydedilemedi.");
          return false;
        }
        showPreview(field, data.url + "?t=" + Date.now());
        var input = inputFor(field);
        if (input) input.value = "";
        statusFor(field, "Görsel kaydedildi.");
        return true;
      })
      .catch(function () {
        statusFor(field, "Kaydedilemedi.");
        return false;
      });
  }

  function takeFile(field, file) {
    if (!file) return;
    var name = (file.name || "").toLowerCase();
    var type = (file.type || "").toLowerCase();
    if (
      name &&
      !/\.(png|jpe?g)$/.test(name) &&
      type !== "image/png" &&
      type !== "image/jpeg"
    ) {
      statusFor(field, "Yalnızca PNG veya JPG.");
      return;
    }
    activeField = field;
    assignFile(inputFor(field), file);
    showPreview(field, URL.createObjectURL(file));
    if (boot.questionId) uploadExisting(field, file);
    else statusFor(field, "Görsel forma eklendi. Kaydet ile soruya yazılır.");
  }

  document.querySelectorAll(".pe-q-add").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var field = btn.getAttribute("data-field") || "image";
      activeField = field;
      var input = inputFor(field);
      if (input) input.click();
    });
  });

  document.querySelectorAll('.pe-q-media input[type="file"]').forEach(function (input) {
    input.addEventListener("change", function () {
      var field = input.getAttribute("name") || "image";
      var file = input.files && input.files[0];
      if (file) takeFile(field, file);
    });
  });

  document.querySelectorAll(".pe-q-edit").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var field = btn.getAttribute("data-field") || "image";
      var img = previewFor(field);
      if (!img || img.hidden || !img.src) {
        statusFor(field, "Önce bir görsel ekleyin.");
        return;
      }
      if (!window.PeImageEdit) {
        statusFor(field, "Düzenleyici yüklenemedi.");
        return;
      }
      window.PeImageEdit.open({
        src: img.src,
        imgEl: img,
        imageField: field,
        questionSaveUrl: boot.questionId ? boot.questionImageUrl || "" : "",
        localFileSel: boot.questionId ? "" : img.getAttribute("data-file-input") || "",
      });
    });
  });

  document.querySelectorAll(".pe-q-del").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var field = btn.getAttribute("data-field") || "image";
      if (!window.confirm("Görsel silinsin mi?")) return;
      deleteExisting(field);
    });
  });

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
    var tag = (ev.target && ev.target.tagName) || "";
    if (tag === "TEXTAREA" || tag === "INPUT") return;
    ev.preventDefault();
    takeFile(activeField, file);
  });

  document.querySelectorAll(".pe-q-media").forEach(function (box) {
    box.addEventListener("pointerdown", function () {
      activeField = box.getAttribute("data-field") || "image";
    });
  });
})();
