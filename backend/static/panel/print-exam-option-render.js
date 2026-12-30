/* Fiziki deneme şık metni: çözüm başlığı yapılandırması uygulanmaz; kullanıcının kalın/altı çizili/renk/matematik biçimi korunur. */
(function () {
  function optionHtml(text, render) {
    var R = render || window.KpssMathRender;
    if (!R) return null;
    var src = String(text || "");
    if (!R.examStoredDocumentHtml) {
      return R.examDocumentHtml ? R.examDocumentHtml(src) : null;
    }
    if (!src.trim()) return "";
    src = R.mergeSplitInlineDollarMath(R.normalizeLatex(R.normalizeMarkup(src)));
    src = R.repairInlineGluedBold(src);
    src = R.collapseItalicQuoteMarkerSpaces(R.tightenMarkdownMarkers(src));
    return R.examStoredDocumentHtml(src);
  }

  window.PeOptionRender = { html: optionHtml };
})();
