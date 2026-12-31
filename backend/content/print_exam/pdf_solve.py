"""PDF’den ayrılan ilkokul sorularına sayfaya bakarak çözüm yazar."""

from __future__ import annotations

import json

from content.ocr_gemini import (
    _model_candidates,
    _post_gemini_model_with_retries,
    gemini_configured,
    is_gemini_quota_error,
)

from .constants import OPTION_SET
from .pdf_math_marks import normalize_math_marks, prepare_json_text, repair_mark_text

_BATCH = 6

_SOLVE_PROMPT = """Bu sayfa ilkokul denemesidir. Aşağıdaki sorular sayfadan ayrıldı.
Görev: her soruyu sayfaya bakarak çöz. Soru metnini ve şıkları yeniden yazma.

Kurallar:
- İlkokul düzeyinde, kısa ve adım adım Türkçe çözüm yaz.
- Matematikte $...$ kullan. Renkli şekilleri sorudaki gibi bırak: satırda {blue}$\\blacktriangledown${/blue}, işlem içinde \\color{blue}{\\blacktriangledown}
- dogru yalnızca A, B, C veya D.
- Emin olmadığın soruda dogru ve cozum boş kalsın. Cevap uydurma.
- dogru alanı doluysa o şıkkı doğru kabul et; çözümü o şıkka göre yaz. Boşsa sayfaya bakarak çöz.

JSON:
{"cozumler":[{"no":1,"dogru":"B","cozum":"..."}]}
"""


def _payload(raw: str) -> dict:
    text = prepare_json_text(repair_mark_text(raw or ""))
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _ask(blob: bytes, mime: str, prompt: str) -> dict:
    last: Exception | None = None
    for model in _model_candidates():
        try:
            raw = _post_gemini_model_with_retries(
                blob,
                mime,
                model,
                prompt,
                timeout=240 if mime == "application/pdf" else 90,
                json_mode=True,
            )
            data = _payload(raw)
            if data.get("cozumler"):
                return data
            last = RuntimeError("Çözüm yanıtı okunamadı.")
        except RuntimeError as exc:
            last = exc
            if is_gemini_quota_error(exc):
                raise
    raise last or RuntimeError("Çözüm üretilemedi.")


def attach_solutions(
    blob: bytes,
    mime: str,
    rows: list[dict],
    grade: int = 4,
) -> list[str]:
    """Satırlara dogru ve cozum yazar. Başarısız partiler uyarı döner."""
    warnings: list[str] = []
    if not rows or not gemini_configured():
        return warnings
    grade_line = "3. sınıf" if int(grade or 4) == 3 else "4. sınıf"
    missed = 0
    for start in range(0, len(rows), _BATCH):
        chunk = rows[start : start + _BATCH]
        listing = []
        for offset, row in enumerate(chunk):
            opts = row.get("options") or {}
            listing.append(
                {
                    "no": start + offset + 1,
                    "soru": row.get("stem") or "",
                    "A": opts.get("A") or "",
                    "B": opts.get("B") or "",
                    "C": opts.get("C") or "",
                    "D": opts.get("D") or "",
                    "dogru": row.get("dogru") or "",
                }
            )
        prompt = (
            _SOLVE_PROMPT
            + f"\nSınıf: {grade_line}.\nSorular:\n"
            + json.dumps(listing, ensure_ascii=False)
        )
        try:
            data = _ask(blob, mime, prompt)
        except RuntimeError as exc:
            if is_gemini_quota_error(exc):
                warnings.append("Çözüm üretimi kota nedeniyle durdu; sorular çözümsüz kaydedildi.")
                return warnings
            missed += len(chunk)
            continue
        by_no = {}
        for item in data.get("cozumler") or []:
            if isinstance(item, dict) and str(item.get("no") or "").isdigit():
                by_no[int(item["no"])] = item
        for offset, row in enumerate(chunk):
            item = by_no.get(start + offset + 1) or {}
            solution = normalize_math_marks(str(item.get("cozum") or item.get("solution") or "").strip())
            letter = str(item.get("dogru") or item.get("dogru_cevap") or "").strip().upper()
            if letter not in OPTION_SET:
                letter = ""
            if solution:
                row["cozum"] = solution[:8000]
            if letter and not row.get("dogru"):
                row["dogru"] = letter
            if not solution:
                missed += 1
    if missed:
        warnings.append(f"{missed} sorunun çözümü üretilemedi.")
    return warnings
