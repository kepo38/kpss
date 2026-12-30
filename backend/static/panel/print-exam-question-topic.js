(function () {
  var grade = document.querySelector('select[name="sinif"]');
  var subject = document.querySelector('select[name="subject_id"]');
  var topic = document.querySelector('select[name="topic_id"]');
  var subWrap = document.getElementById("pe-subtopic-wrap");
  var subSelect = subWrap ? subWrap.querySelector('select[name="subtopic"]') : null;
  var subDataEl = document.getElementById("pe-subtopics-data");
  var subMap = {};
  if (subDataEl) {
    try {
      subMap = JSON.parse(subDataEl.textContent || "{}") || {};
    } catch (err) {
      subMap = {};
    }
  }
  if (!subject || !topic) return;

  function syncSubtopics() {
    if (!subWrap || !subSelect) return;
    var tid = topic.value || "";
    var list = (tid && subMap[tid]) || [];
    var keep = subSelect.value || subSelect.getAttribute("data-selected") || "";
    subSelect.setAttribute("data-selected", "");
    subSelect.innerHTML = "";
    var blank = document.createElement("option");
    blank.value = "";
    blank.textContent = "Ünite genel (alt konu yok)";
    subSelect.appendChild(blank);
    if (!list.length) {
      subWrap.hidden = true;
      subSelect.value = "";
      return;
    }
    var matched = "";
    list.forEach(function (name) {
      var opt = document.createElement("option");
      opt.value = name;
      opt.textContent = name;
      if (name === keep) matched = name;
      subSelect.appendChild(opt);
    });
    subSelect.value = matched;
    subWrap.hidden = false;
  }

  function syncGrade() {
    if (!grade) return;
    var g = grade.value || "4";
    var keep = subject.value;
    Array.prototype.forEach.call(subject.options, function (opt) {
      if (!opt.value) return;
      var match = (opt.getAttribute("data-grade") || "4") === g;
      opt.hidden = !match;
      opt.disabled = !match;
    });
    var current = null;
    Array.prototype.forEach.call(subject.options, function (opt) {
      if (opt.value === keep) current = opt;
    });
    if (!current || current.disabled) subject.value = "";
  }

  function sync() {
    syncGrade();
    var sid = subject.value;
    var keep = topic.value;
    var g = grade ? grade.value || "4" : "";
    Array.prototype.forEach.call(topic.options, function (opt) {
      if (!opt.value) return;
      var match = !!sid && opt.getAttribute("data-subject") === sid;
      if (g && (opt.getAttribute("data-grade") || "4") !== g) match = false;
      opt.hidden = !match;
      opt.disabled = !match;
    });
    var current = null;
    Array.prototype.forEach.call(topic.options, function (opt) {
      if (opt.value === keep) current = opt;
    });
    if (!sid || !current || current.disabled) topic.value = "";
    syncSubtopics();
  }

  if (grade) grade.addEventListener("change", sync);
  subject.addEventListener("change", sync);
  topic.addEventListener("change", syncSubtopics);
  sync();
})();
