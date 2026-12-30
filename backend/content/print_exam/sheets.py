"""Sıralı A4 sayfalar — forma montajı yok; matbaa A3’e kendisi dizer."""

from __future__ import annotations

from .constants import QUESTIONS_PER_SHEET


def _row_slots(row) -> int:
    """Görsel / uzun kök iki yuva kaplar; kısa soru bir yuva."""
    if not isinstance(row, dict):
        return 1
    if row.get("has_image") or row.get("figure_svg") or row.get("map_uri") or row.get("is_visual"):
        return 2
    q = row.get("question")
    stem = getattr(q, "stem", "") or ""
    if len(stem) > 220 or row.get("scenario_stem"):
        return 2
    return 1


def _tr_upper(text: str) -> str:
    return (text or "").replace("i", "İ").replace("ı", "I").upper()


def _row_subject(row) -> str:
    if isinstance(row, dict):
        return (row.get("subject") or "").strip()
    return ""


def chunk_question_sheets(rows: list, size: int = QUESTIONS_PER_SHEET) -> list[list]:
    """Soruları sırayla A4 yapraklarına böler; her ders yeni sayfadan başlar."""
    if not rows:
        return []
    cap = max(1, int(size or QUESTIONS_PER_SHEET))
    pages: list[list] = []
    cur: list = []
    used = 0
    cur_subject = None
    for row in rows:
        subject = _row_subject(row)
        w = _row_slots(row)
        if cur and (subject != cur_subject or used + w > cap):
            pages.append(cur)
            cur, used = [], 0
        cur.append(row)
        used += w
        cur_subject = subject
    if cur:
        pages.append(cur)
    return pages


def _row_number(row) -> int:
    if isinstance(row, dict):
        try:
            return int(row.get("number") or 0)
        except (TypeError, ValueError):
            return 0
    return 0


def decorate_question_pages(pages: list[list], first_page_no: int = 2) -> list[dict]:
    """Soru yaprağı başlığı: ders başlangıcı / devam, sütun satırı, son sayfa."""
    first_no: dict[str, int] = {}
    for rows in pages:
        for row in rows:
            name = _row_subject(row)
            num = _row_number(row)
            if name and name not in first_no and num:
                first_no[name] = num
    out: list[dict] = []
    n = len(pages)
    for i, rows in enumerate(pages):
        lead = _row_subject(rows[0]) if rows else ""
        lead_no = _row_number(rows[0]) if rows else 0
        banner = f"{_tr_upper(lead)} TESTİ" if lead else "DENEME SINAVI"
        is_start = bool(lead) and first_no.get(lead) == lead_no
        out.append(
            {
                "rows": rows,
                "banner": banner,
                "is_start": is_start,
                "col_rows": max(1, (len(rows) + 1) // 2),
                "is_last": i == n - 1,
                "page_no": i + first_page_no,
            }
        )
    return out


def booklet_sheet_plan(rows: list) -> tuple[list[list], int, int]:
    """Kapak + optik + soru yaprakları + arka kapak. Dolgu sayfası yok."""
    pages = chunk_question_sheets(rows)
    total = len(pages) + 3
    return pages, 0, total
