"""36 haftalık müfredat takvimi ve soru → hafta eşlemesi."""

from __future__ import annotations

from .bank import ILKOKUL_CURRICULUM, classify_ilkokul_subtopic
from .curriculum_weeks_data import CURRICULUM_WEEKS
from .grade3_bank import ILKOKUL3_CURRICULUM

FIRST_WEEK = 1
TERM_END_WEEK = 18
LAST_TOPIC_WEEK = 32
LAST_WEEK = 36
CALENDAR_GRADES = (3, 4)

# (sıra, ad, kod, başlangıç, bitiş, not)
ACADEMIC_MONTHS: tuple[tuple[int, str, str, int, int, str], ...] = (
    (1, "Eylül", "EYLUL", 1, 4, ""),
    (2, "Ekim", "EKIM", 5, 8, ""),
    (3, "Kasım", "KASIM", 9, 11, "Ara tatil hariç"),
    (4, "Aralık", "ARALIK", 12, 15, ""),
    (5, "Ocak", "OCAK", 16, 18, "Sömestr öncesi"),
    (6, "Şubat", "SUBAT", 19, 21, "Sömestr sonrası"),
    (7, "Mart", "MART", 22, 25, ""),
    (8, "Nisan", "NISAN", 26, 28, "2. ara tatil hariç"),
    (9, "Mayıs", "MAYIS", 29, 32, ""),
    (10, "Haziran", "HAZIRAN", 33, 36, "Yıl sonu final"),
)
FINAL_REVIEW_MONTH = 10


def month_by_order(order) -> dict | None:
    for row in academic_months():
        if str(row["order"]) == str(order or "").strip():
            return row
    return None


def academic_months() -> list[dict]:
    return [
        {
            "order": order,
            "name": name,
            "code": code,
            "week_start": start,
            "week_end": end,
            "note": note,
            "is_final_review_month": order == FINAL_REVIEW_MONTH,
        }
        for order, name, code, start, end, note in ACADEMIC_MONTHS
    ]


def week_label(start: int, end: int) -> str:
    return f"{start}. hafta" if start == end else f"{start}–{end}. hafta"


def curriculum_for_grade(grade: int):
    return ILKOKUL3_CURRICULUM if int(grade) == 3 else ILKOKUL_CURRICULUM


def in_range(span: tuple[int, int], start: int, end: int) -> bool:
    """Konu sınır haftasından sonra başlamıyorsa ve aralıkla kesişiyorsa açıktır."""
    return span[0] <= end and span[1] >= start


def question_span(question) -> tuple[int, int] | None:
    slug = question.topic.slug
    weeks = CURRICULUM_WEEKS.get(slug)
    if not weeks:
        return None
    row = weeks.get((question.subtopic or "").strip())
    if row is None:
        guessed = classify_ilkokul_subtopic(slug, question.stem or "")
        row = weeks.get(guessed)
    if row is not None:
        return row[0], row[1]
    # Alt konu bilinmiyorsa konunun son alt konusu başlayınca açılır.
    latest_start = max(w[0] for w in weeks.values())
    return latest_start, max(w[1] for w in weeks.values())


def span_allowed(span: tuple[int, int] | None, start: int, end: int) -> bool:
    if span is None:
        return start <= FIRST_WEEK and end >= LAST_TOPIC_WEEK
    return in_range(span, start, end)


def calendar_tree(grade: int, start: int = FIRST_WEEK, end: int = LAST_WEEK) -> list[dict]:
    """Ders → konu → alt konu ağacı; aralık dışındaki alt konular kilitli işaretlenir."""
    tree = []
    for slug, name, _order, topics in curriculum_for_grade(grade):
        topic_rows = []
        opened = total = 0
        for t_slug, t_name in topics:
            subs = []
            for sub, (w_start, w_end, months) in sorted(
                CURRICULUM_WEEKS.get(t_slug, {}).items(), key=lambda item: item[1][:2]
            ):
                ok = in_range((w_start, w_end), start, end)
                total += 1
                opened += ok
                subs.append(
                    {
                        "name": sub,
                        "weeks": week_label(w_start, w_end),
                        "months": months,
                        "open": ok,
                    }
                )
            topic_rows.append(
                {"name": t_name, "subs": subs, "open": sum(s["open"] for s in subs)}
            )
        tree.append(
            {
                "slug": slug,
                "name": name,
                "topics": topic_rows,
                "open": opened,
                "locked": total - opened,
                "total": total,
            }
        )
    return tree
