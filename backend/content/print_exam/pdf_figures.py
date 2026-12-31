"""Sorudaki harita, kroki ve şekli sayfadan kırpıp soruya bağlar."""

from __future__ import annotations

from .pdf_chunks import crop_page_png

_FIGURE_HINT = (
    "yukarıdaki",
    "yukarıda",
    "şekilde",
    "sekilde",
    "görselde",
    "gorselde",
    "harita",
    "kroki",
    "aşağıdaki gibi",
)


def needs_figure(row: dict) -> bool:
    if row.get("gorsel_kutu"):
        return True
    blob = " ".join(
        [str(row.get("stem") or ""), *[str(v) for v in (row.get("options") or {}).values()]]
    ).casefold()
    return any(hint in blob for hint in _FIGURE_HINT)


def _box(raw) -> list[float]:
    if isinstance(raw, dict):
        raw = raw.get("kutu") or raw.get("bbox") or []
    if not isinstance(raw, (list, tuple)) or len(raw) < 4:
        return []
    try:
        return [float(v) for v in raw[:4]]
    except (TypeError, ValueError):
        return []


def attach_row_figures(pdf: bytes, rows: list[dict]) -> list[str]:
    missing = 0
    for row in rows:
        page = row.get("sayfa")
        if not isinstance(page, int):
            continue
        box = _box(row.get("gorsel_kutu"))
        if box:
            png = crop_page_png(pdf, page, box)
            if png:
                row["gorsel_png"] = png
            elif needs_figure(row):
                missing += 1
        elif needs_figure(row):
            missing += 1
        boxes = row.get("sik_kutulari") or {}
        if isinstance(boxes, dict) and boxes:
            crops = {}
            for letter in "ABCD":
                piece = _box(boxes.get(letter))
                if not piece:
                    continue
                png = crop_page_png(pdf, page, piece)
                if png:
                    crops[letter] = png
            if crops:
                row["sik_png"] = crops
    if not missing:
        return []
    return [f"{missing} sorunun şekli sayfadan kırpılamadı."]
