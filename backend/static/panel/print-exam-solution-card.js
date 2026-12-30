/* Çözüm metninde adım başlıklarını, şık harflerini ve sonuç cümlesini vurgular. Metni değiştirmez. */
(function () {
  var FINAL = /[Dd]oğru\s+(?:cevap|yanıt|seçenek|şık)\s*:?\s*[A-E](?:\s*(?:seçeneği|şıkk[ıi]|şık)\S*|'?\S*)?[.!]?$/;

  function wrap(node, start, end, cls) {
    var range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, end);
    var span = document.createElement("span");
    span.className = cls;
    range.surroundContents(span);
  }

  function markLetter(el) {
    var node = el.firstChild;
    if (node && node.tagName === "STRONG") node = node.firstChild;
    if (!node || node.nodeType !== 3) return;
    var m = node.data.match(/^([A-E]\))/) || node.data.match(/^([A-E])(?=\s+(?:seçene|şık))/);
    if (m) wrap(node, 0, m[1].length, "sol-let");
  }

  function isStep(p) {
    var only = p.firstElementChild;
    return (
      p.childNodes.length === 1 && only && only.tagName === "STRONG" &&
      !only.querySelector("[class*='rich-']") &&
      p.textContent.trim().length <= 90 && !/[.!?]$/.test(p.textContent.trim())
    );
  }

  function markFinal(p) {
    var text = p.textContent.replace(/\s+$/, "");
    var m = text.match(FINAL);
    if (!m) return;
    // Eşleşmenin başladığı metin düğümünü bul.
    var offset = m.index;
    var node = p.firstChild;
    while (node && offset >= node.textContent.length) {
      offset -= node.textContent.length;
      node = node.nextSibling;
    }
    if (!node || (node.nodeType !== 3 && offset > 0)) return;
    var range = document.createRange();
    if (node.nodeType === 3) range.setStart(node, offset);
    else range.setStartBefore(node);
    range.setEndAfter(p.lastChild);
    var span = document.createElement("span");
    span.className = "sol-final";
    span.appendChild(range.extractContents());
    p.appendChild(span);
  }

  function decorate(root) {
    if (!root || !root.firstElementChild || root.firstElementChild.hasAttribute("data-sol")) return;
    // Otomatik şık yapılandırması "A) …" satırlarını kalın maddeye çevirmesin; metin yazıldığı gibi kalsın.
    var P = window.PePrintRender;
    var raw = root.getAttribute("data-raw");
    if (raw && P && P.optionBlocksHtml && window.PeOptionRender) {
      var html = P.optionBlocksHtml(raw);
      if (html) root.innerHTML = html;
    }
    if (!root.firstElementChild) return;
    root.firstElementChild.setAttribute("data-sol", "1");
    root.querySelectorAll(":scope > p").forEach(function (p) {
      if (isStep(p)) p.classList.add("sol-step");
      else markLetter(p);
    });
    root.querySelectorAll("li").forEach(markLetter);
    var last = root.lastElementChild;
    if (last && last.tagName === "P") markFinal(last);
  }

  function setKey(box, letter) {
    var key = box && box.querySelector(".q-sol-key");
    if (!key) return;
    key.hidden = !letter;
    key.querySelector("b").textContent = letter || "";
  }

  window.PeSolutionCard = { decorate: decorate, setKey: setKey };

  function init() {
    document.querySelectorAll(".q-sol-body, div.pe-sol-text").forEach(function (root) {
      decorate(root);
      // Yazdır düğmesi metni yeniden çizer.
      new MutationObserver(function () { decorate(root); }).observe(root, { childList: true });
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
