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
  var undoStacks = {};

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

  function whitenBtnFor(field) {
    var box = media(field);
    return box ? box.querySelector(".pe-q-whiten") : null;
  }

  function undoBtnFor(field) {
    var box = media(field);
    return box ? box.querySelector(".pe-q-undo") : null;
  }

  function syncUndoBtn(field) {
    var btn = undoBtnFor(field);
    if (!btn) return;
    var stack = undoStacks[field] || [];
    btn.hidden = stack.length === 0;
  }

  function pushUndo(field, entry) {
    if (!entry) return;
    if (!undoStacks[field]) undoStacks[field] = [];
    undoStacks[field].push(entry);
    if (undoStacks[field].length > 10) undoStacks[field].shift();
    syncUndoBtn(field);
  }

  function clearUndo(field) {
    undoStacks[field] = [];
    syncUndoBtn(field);
  }

  function snapshotCurrent(field) {
    var img = previewFor(field);
    if (!img || img.hidden || !img.src) return Promise.resolve(null);
    var input = inputFor(field);
    if (!boot.questionId && input && input.files && input.files[0]) {
      var prevFile = input.files[0];
      return Promise.resolve({
        file: prevFile,
        name: prevFile.name || "orijinal.png",
      });
    }
    return fetch(img.src, { credentials: "same-origin", cache: "no-cache" })
      .then(function (res) {
        if (!res.ok) return null;
        return res.blob();
      })
      .then(function (blob) {
        if (!blob) return null;
        var ext = blob.type === "image/jpeg" ? ".jpg" : ".png";
        return {
          blob: blob,
          name: "orijinal" + ext,
        };
      })
      .catch(function () {
        return null;
      });
  }

  function showPreview(field, src) {
    var img = previewFor(field);
    if (!img) return;
    img.hidden = false;
    img.src = src;
    var delBtn = delBtnFor(field);
    if (delBtn) delBtn.hidden = false;
    var wBtn = whitenBtnFor(field);
    if (wBtn) wBtn.hidden = false;
    syncUndoBtn(field);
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
    var wBtn = whitenBtnFor(field);
    if (wBtn) wBtn.hidden = true;
    var scanHint = document.querySelector(
      '.pe-q-telegram-scan[data-field="' + field + '"]'
    );
    if (scanHint) scanHint.hidden = true;
    clearUndo(field);
  }

  function undoLast(field) {
    var stack = undoStacks[field] || [];
    if (!stack.length) {
      statusFor(field, "Geri alınacak önceki görsel yok.");
      syncUndoBtn(field);
      return;
    }
    var prev = stack.pop();
    syncUndoBtn(field);
    if (boot.questionId && boot.questionImageUrl) {
      var blob = prev.blob || prev.file;
      if (!blob) {
        statusFor(field, "Önceki görsel geri yüklenemedi.");
        return;
      }
      var fd = new FormData();
      fd.append("field", field);
      fd.append("action", "restore");
      fd.append("image", blob, prev.name || "orijinal.png");
      statusFor(field, "Önceki görsel geri yükleniyor…");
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
            pushUndo(field, prev);
            statusFor(field, (data && data.error) || "Geri alma başarısız.");
            return;
          }
          showPreview(field, data.url + "?t=" + Date.now());
          statusFor(field, "Önceki görsele geri dönüldü.");
        })
        .catch(function () {
          pushUndo(field, prev);
          statusFor(field, "Geri alma başarısız.");
        });
      return;
    }
    var prevFile = prev.file;
    if (!prevFile && prev.blob) {
      prevFile = new File([prev.blob], prev.name || "orijinal.png", {
        type: prev.blob.type || "image/png",
      });
    }
    if (!prevFile) return;
    assignFile(inputFor(field), prevFile);
    showPreview(field, URL.createObjectURL(prevFile));
    statusFor(field, "Önceki görsele geri dönüldü.");
  }

  function whitenExisting(field) {
    var img = previewFor(field);
    if (!img || img.hidden || !img.src) {
      statusFor(field, "Önce bir görsel ekleyin.");
      return;
    }
    if (boot.questionId && boot.questionImageUrl) {
      statusFor(field, "Zemin beyazlatılıyor (300 DPI)…");
      snapshotCurrent(field).then(function (backup) {
        var fd = new FormData();
        fd.append("field", field);
        fd.append("action", "whiten");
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
              statusFor(field, (data && data.error) || "Zemin beyazlatılamadı.");
              return;
            }
            if (backup) pushUndo(field, backup);
            showPreview(field, data.url + "?t=" + Date.now());
            statusFor(
              field,
              "Zemin beyazlatıldı (300 DPI). Beğenmezseniz «Geri Al» ile eski hâline dönebilirsiniz."
            );
          })
          .catch(function () {
            statusFor(field, "Zemin beyazlatılamadı.");
          });
      });
      return;
    }
    if (!window.PeImageEdit || !window.PeImageEdit.whitenCanvas) {
      statusFor(field, "Düzenleyici yüklenemedi.");
      return;
    }
    statusFor(field, "Zemin beyazlatılıyor…");
    snapshotCurrent(field).then(function (backup) {
      var tmp = new Image();
      tmp.crossOrigin = "anonymous";
      tmp.onload = function () {
        var c = document.createElement("canvas");
        c.width = tmp.naturalWidth || tmp.width;
        c.height = tmp.naturalHeight || tmp.height;
        c.getContext("2d").drawImage(tmp, 0, 0);
        var cleaned = window.PeImageEdit.whitenCanvas(c);
        cleaned.toBlob(function (blob) {
          if (!blob) {
            statusFor(field, "Zemin beyazlatılamadı.");
            return;
          }
          if (backup) pushUndo(field, backup);
          var file = new File([blob], "soru-beyaz.png", { type: "image/png" });
          assignFile(inputFor(field), file);
          showPreview(field, URL.createObjectURL(file));
          statusFor(
            field,
            "Zemin beyazlatıldı. Beğenmezseniz «Geri Al» ile eski hâline dönebilirsiniz."
          );
        }, "image/png");
      };
      tmp.onerror = function () {
        statusFor(field, "Görsel okunamadı.");
      };
      tmp.src = img.src;
    });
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
        clearUndo(field);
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
    clearUndo(field);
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
      snapshotCurrent(field).then(function (backup) {
        window.PeImageEdit.open({
          src: img.src,
          imgEl: img,
          imageField: field,
          questionSaveUrl: boot.questionId ? boot.questionImageUrl || "" : "",
          localFileSel: boot.questionId ? "" : img.getAttribute("data-file-input") || "",
          onSaved: function () {
            if (backup) pushUndo(field, backup);
            statusFor(
              field,
              "Görsel güncellendi. Beğenmezseniz «Geri Al» ile eski hâline dönebilirsiniz."
            );
          },
        });
      });
    });
  });

  document.querySelectorAll(".pe-q-whiten").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var field = btn.getAttribute("data-field") || "image";
      whitenExisting(field);
    });
  });

  document.querySelectorAll(".pe-q-undo").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var field = btn.getAttribute("data-field") || "image";
      undoLast(field);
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

  window.addEventListener("message", function (ev) {
    if (!ev || !ev.data || ev.data.type !== "pe-qimg-deleted") return;
    var field = ev.data.field || "";
    if (field === "image" || field === "image_2") {
      hidePreview(field);
      statusFor(field, "Görsel silindi.");
    }
  });
})();
