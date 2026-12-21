"""Kitapçık yerleşimi — iki sütun, otomatik numara, görsel/matematik alanları."""

from __future__ import annotations

import base64
import re
import secrets

from content.map_question_renderer import render_map_question
from content.models import PrintExam, PrintExamItem, Question, Subject
from content.svg_sanitize import sanitize_figure_svg

from .constants import OPTIONS, TOKEN_LENGTH
from .omr_form import optical_form_svg, subject_sort_key


def new_print_exam_token() -> str:
    raw = secrets.token_urlsafe(10).replace("-", "x").replace("_", "y")
    return raw[:TOKEN_LENGTH]


def parent_scan_url(exam: PrintExam, request=None) -> str:
    path = f"/optik/{exam.public_token}/"
    base = (exam.public_base_url or "").strip().rstrip("/")
    if base:
        return f"{base}{path}"
    if request is not None:
        return request.build_absolute_uri(path)
    return path


def replace_exam_questions(exam: PrintExam, public_ids: list[str]) -> int:
    """Soru sırasını 1…n yeniden numaralandır. Mükerrer id atlanır."""
    seen: set[str] = set()
    ordered: list[str] = []
    for pid in public_ids:
        pid = (pid or "").strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        ordered.append(pid)
    by_id = {
        q.public_id: q
        for q in Question.objects.filter(
            public_id__in=ordered,
            is_published=True,
            topic__subject__content_bank=Subject.BANK_ILKOKUL,
        )
    }
    PrintExamItem.objects.filter(exam=exam).delete()
    n = 0
    for pid in ordered:
        q = by_id.get(pid)
        if q is None:
            continue
        n += 1
        PrintExamItem.objects.create(exam=exam, question=q, number=n)
    return n


_FRAC_RE = re.compile(
    r"^\$?\\?(?:d|t)?frac\{[^}]+\}\{[^}]+\}\$?$|^\d+\s*/\s*\d+$",
    re.I,
)
_NUM_RE = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def _plain_option(text: str) -> str:
    t = (text or "").strip()
    t = t.replace("$", "").strip()
    return t


def option_layout(texts: list[str], *, visual: bool = False) -> str:
    """row = kısa şık yan yana; grid = 2×2; stack = alt alta."""
    if visual:
        return "stack"
    plains = [_plain_option(t) for t in texts]
    if not plains:
        return "stack"

    def is_short(p: str) -> bool:
        if not p:
            return True
        if _NUM_RE.match(p) or _FRAC_RE.match(p) or "frac" in p.lower():
            return True
        if " " not in p and "–" not in p and "-" not in p and len(p) <= 18:
            return True
        return False

    if all(is_short(p) for p in plains):
        return "row"
    if all(len(p) <= 42 for p in plains):
        return "grid"
    return "stack"


def booklet_questions(exam: PrintExam, kind: str = "A") -> list[dict]:
    from .assemble import ordered_items_for_booklet

    from .layout import nudge_map

    items = ordered_items_for_booklet(exam, kind)
    nudges = nudge_map(exam, kind)
    rows: list[dict] = []
    last_scenario = None
    last_subject = None
    local_no = 0
    print_no = 0
    for item in items:
        print_no += 1
        q: Question = item.question
        scenario_stem = ""
        if q.scenario_id and q.scenario_id != last_scenario:
            scenario_stem = q.scenario.stem if q.scenario else ""
            last_scenario = q.scenario_id
        options = []
        for letter in OPTIONS:
            key = letter.lower()
            options.append(
                {
                    "letter": letter,
                    "text": getattr(q, f"option_{key}"),
                    "image": getattr(q, f"option_{key}_image"),
                }
            )
        figure = sanitize_figure_svg(q.figure_svg) if (q.figure_svg or "").strip() else ""
        map_uri = ""
        if q.map_template:
            try:
                png = render_map_question(q.map_template, q.map_markers)
                map_uri = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
            except Exception:
                map_uri = ""
        layout = option_layout(
            [opt["text"] for opt in options],
            visual=bool(q.options_are_images),
        )
        subject_name = q.topic.subject.name
        if subject_name != last_subject:
            local_no = 0
            last_subject = subject_name
        local_no += 1
        rows.append(
            {
                "number": print_no,
                "item_number": item.number,
                "display_number": local_no,
                "question": q,
                "subject": q.topic.subject.name,
                "subject_slug": q.topic.subject.slug,
                "nudge_mm": nudges.get(q.public_id, 0),
                "topic": q.topic.name,
                "scenario_stem": scenario_stem,
                "options": options,
                "is_visual": q.options_are_images,
                "option_layout": layout,
                "compact_options": layout == "row",
                "table_mode": q.option_table,
                "figure_svg": figure,
                "has_image": bool(q.image),
                "map_uri": map_uri,
            }
        )
    return rows


def subject_groups_for_exam(
    exam: PrintExam, kind: str = "A"
) -> list[tuple[str, list[int]]]:
    """Ders sütunları — 4. sınıf sırası (Türkçe, Mat, Fen, Sosyal, Din, İng)."""
    from .assemble import ordered_items_for_booklet

    buckets: dict[str, dict] = {}
    for print_no, item in enumerate(ordered_items_for_booklet(exam, kind), start=1):
        subj = item.question.topic.subject
        row = buckets.get(subj.slug)
        if row is None:
            row = {"name": subj.name, "slug": subj.slug, "numbers": []}
            buckets[subj.slug] = row
        row["numbers"].append(print_no)
    ordered = sorted(
        buckets.values(),
        key=lambda r: subject_sort_key(r["slug"], r["name"]),
    )
    return [(r["name"], r["numbers"]) for r in ordered]


def optical_svg_for(
    exam: PrintExam,
    request=None,
    *,
    logo_href: str = "",
    booklet_kind: str = "",
) -> str:
    kind = "B" if (booklet_kind or "").upper() == "B" else "A"
    groups = subject_groups_for_exam(exam, kind if booklet_kind else "A")
    return optical_form_svg(
        question_count=exam.question_count,
        qr_url=parent_scan_url(exam, request),
        title=exam.title,
        school=exam.school_name,
        grade_label=exam.get_grade_display(),
        exam_date=exam.exam_date.strftime("%d.%m.%Y") if exam.exam_date else "",
        groups=groups or None,
        logo_href=logo_href,
        booklet_kind=booklet_kind,
    )
