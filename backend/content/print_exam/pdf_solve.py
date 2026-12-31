"""PDF’den ayrılan ilkokul sorularına sayfaya bakarak çözüm yazar."""

from __future__ import annotations

import json
import re

from content.ocr_gemini import (
    _model_candidates,
    _post_gemini_model_with_retries,
    gemini_configured,
    is_gemini_quota_error,
)

from .constants import OPTION_SET
from .pdf_math_marks import normalize_math_marks, prepare_json_text, repair_mark_text

_BATCH = 6
_STOP = {
    "asagidaki", "asagidakilerden", "hangisi", "hangisinde", "gore", "verilen",
    "bilgiler", "ifade", "cumle", "soru", "dogru", "yanlis", "buna", "icin",
}

_SOLVE_PROMPT = """Bu sayfa ilkokul denemesidir. Aşağıdaki sorular sayfadan ayrıldı.
Görev: her soruyu sayfaya bakarak çöz. Soru metnini ve şıkları yeniden yazma.
Yalnızca listedeki soruları çöz. Sayfada görünen başka sorunun çözümünü yazma.
Her yanıtta listedeki no değerini aynen kullan.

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


def _fold(text: str) -> str:
    table = str.maketrans("çğıöşüâîû", "cgiosuaiu")
    return (text or "").replace("İ", "i").replace("I", "i").lower().translate(table)


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{4,}", _fold(text))
    return {w for w in words if w not in _STOP}


def solution_matches_row(row: dict, solution: str) -> bool:
    """Çözüm bu sorunun köküne ait değilse yazılmaz."""
    sol = _tokens(solution)
    if not sol:
        return False
    opts = row.get("options") or {}
    own_text = " ".join([str(row.get("stem") or ""), *[str(v) for v in opts.values()]])
    own = _tokens(own_text)
    if not own:
        return True
    folded = _fold(solution)
    hits = sum(1 for tok in own if tok in folded)
    return hits >= 1 or len(own) <= 2


def _batch_pdf(pdf: bytes, rows: list[dict]) -> bytes:
    pages = sorted(
        {
            int(row["sayfa"])
            for row in rows
            if isinstance(row.get("sayfa"), int) and int(row["sayfa"]) >= 0
        }
    )
    if not pages or not (pdf or b"").lstrip().startswith(b"%PDF"):
        return pdf
    try:
        import fitz
    except ImportError:
        return pdf
    src = fitz.open(stream=pdf, filetype="pdf")
    try:
        part = fitz.open()
        for index in pages:
            if 0 <= index < src.page_count:
                part.insert_pdf(src, from_page=index, to_page=index)
        blob = part.tobytes() if part.page_count else pdf
        part.close()
        return blob
    finally:
        src.close()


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


def _apply_batch(blob: bytes, mime: str, chunk: list[dict], grade_line: str) -> int:
    listing = []
    for offset, row in enumerate(chunk):
        opts = row.get("options") or {}
        listing.append(
            {
                "no": offset + 1,
                "ders": row.get("ders") or "",
                "soru_no": row.get("soru_no") or 0,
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
    data = _ask(blob, mime, prompt)
    by_no = {}
    by_pair = {}
    for item in data.get("cozumler") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("no") or "").isdigit():
            by_no[int(item["no"])] = item
        ders = str(item.get("ders") or "")
        soru_no = item.get("soru_no")
        if ders and str(soru_no or "").isdigit():
            by_pair[(ders, int(soru_no))] = item
    missed = 0
    for offset, row in enumerate(chunk):
        item = by_no.get(offset + 1) or by_pair.get(
            (str(row.get("ders") or ""), int(row.get("soru_no") or 0))
        ) or {}
        solution = normalize_math_marks(str(item.get("cozum") or item.get("solution") or "").strip())
        letter = str(item.get("dogru") or item.get("dogru_cevap") or "").strip().upper()
        if letter not in OPTION_SET:
            letter = ""
        if solution and solution_matches_row(row, solution):
            row["cozum"] = solution[:8000]
        if letter and not row.get("dogru"):
            row["dogru"] = letter
        if not row.get("cozum"):
            missed += 1
    return missed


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
        piece = _batch_pdf(blob, chunk) if mime == "application/pdf" else blob
        try:
            missed += _apply_batch(piece, mime, chunk, grade_line)
        except RuntimeError as exc:
            if is_gemini_quota_error(exc):
                warnings.append("Çözüm üretimi kota nedeniyle durdu; sorular çözümsüz kaydedildi.")
                return warnings
            missed += len(chunk)
            continue
        retry = [row for row in chunk if not row.get("cozum")]
        if retry:
            try:
                missed -= len(retry)
                missed += _apply_batch(
                    _batch_pdf(blob, retry) if mime == "application/pdf" else blob,
                    mime,
                    retry,
                    grade_line,
                )
            except RuntimeError as exc:
                if is_gemini_quota_error(exc):
                    warnings.append("Çözüm üretimi kota nedeniyle durdu; sorular çözümsüz kaydedildi.")
                    return warnings
    missed = sum(1 for row in rows if not str(row.get("cozum") or "").strip())
    if missed:
        warnings.append(f"{missed} sorunun çözümü üretilemedi.")
    return warnings
