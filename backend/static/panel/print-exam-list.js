(function () {
  function csrfToken() {
    var node = document.querySelector("[name=csrfmiddlewaretoken]");
    return node ? node.value : "";
  }

  document.querySelectorAll("[data-watermark-toggle]").forEach(function (input) {
    input.addEventListener("change", function () {
      var label = input.closest(".pe-wm-toggle");
      var body = new URLSearchParams();
      body.set("include_watermark", input.checked ? "1" : "0");
      input.disabled = true;
      fetch(input.getAttribute("data-url"), {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken(),
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: body.toString(),
      })
        .then(function (res) {
          if (!res.ok) throw new Error("filigran");
          return res.json();
        })
        .then(function (data) {
          input.checked = !!data.include_watermark;
          if (label) label.classList.toggle("is-off", !input.checked);
        })
        .catch(function () {
          input.checked = !input.checked;
        })
        .finally(function () {
          input.disabled = false;
        });
    });
  });
})();
