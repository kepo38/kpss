(function () {
  var subject = document.querySelector('select[name="subject_id"]');
  var topic = document.querySelector('select[name="topic_id"]');
  if (!subject || !topic) return;

  function sync() {
    var sid = subject.value;
    var keep = topic.value;
    Array.prototype.forEach.call(topic.options, function (opt) {
      if (!opt.value) return;
      var match = !!sid && opt.getAttribute("data-subject") === sid;
      opt.hidden = !match;
      opt.disabled = !match;
    });
    var current = null;
    Array.prototype.forEach.call(topic.options, function (opt) {
      if (opt.value === keep) current = opt;
    });
    if (!sid || !current || current.disabled) topic.value = "";
  }

  subject.addEventListener("change", sync);
  sync();
})();
