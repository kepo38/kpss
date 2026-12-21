(function () {
  var video = document.getElementById("scan-video");
  var canvas = document.getElementById("scan-canvas");
  var preview = document.getElementById("scan-preview");
  var fileInput = document.getElementById("form_photo");
  var snapBtn = document.getElementById("scan-snap");
  var startBtn = document.getElementById("scan-start");
  var stream = null;

  function stopCam() {
    if (!stream) return;
    stream.getTracks().forEach(function (t) { t.stop(); });
    stream = null;
  }

  function blobToFile(blob) {
    var dt = new DataTransfer();
    dt.items.add(new File([blob], "optik.jpg", { type: "image/jpeg" }));
    fileInput.files = dt.files;
  }

  if (startBtn && video && navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
    startBtn.addEventListener("click", function () {
      navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false })
        .then(function (s) {
          stream = s;
          video.srcObject = s;
          video.classList.remove("is-hidden");
          if (preview) preview.classList.add("is-hidden");
        })
        .catch(function () {
          startBtn.textContent = "Kamera açılamadı — dosya seçin";
        });
    });
  } else if (startBtn) {
    startBtn.style.display = "none";
  }

  if (snapBtn && canvas && video) {
    snapBtn.addEventListener("click", function () {
      if (!video.videoWidth) return;
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext("2d").drawImage(video, 0, 0);
      canvas.toBlob(function (blob) {
        if (!blob) return;
        blobToFile(blob);
        if (preview) {
          preview.src = URL.createObjectURL(blob);
          preview.classList.remove("is-hidden");
        }
        video.classList.add("is-hidden");
        stopCam();
      }, "image/jpeg", 0.92);
    });
  }

  window.addEventListener("pagehide", stopCam);
})();
