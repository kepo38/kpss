"""Kitapçık yerleşimi — iki sütun, otomatik numara, görsel/matematik alanları."""

from __future__ import annotations

import base64
import re
import secrets
import socket
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from content.map_question_renderer import render_map_question
from content.models import PrintExam, PrintExamItem, Question, Subject
from content.svg_sanitize import sanitize_figure_svg

from .bank import bank_for_grade
from .constants import OPTIONS, TOKEN_LENGTH
from .key_sync import letters_by_question, remap_key
from .omr_form import optical_form_svg


def new_print_exam_token() -> str:
    raw = secrets.token_urlsafe(10).replace("-", "x").replace("_", "y")
    return raw[:TOKEN_LENGTH]


def _lan_ipv4() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
    except OSError:
        return ""
    if ip and not ip.startswith("127."):
        return ip
    return ""


def _phone_base_url() -> str:
    configured = (getattr(settings, "PUBLIC_BASE_URL", "") or "").strip().rstrip("/")
    ip = _lan_ipv4()
    if ip:
        port = "8000"
        if configured:
            parsed = urlparse(configured if "://" in configured else f"http://{configured}")
            if parsed.port:
                port = str(parsed.port)
        return f"http://{ip}:{port}"
    return configured


def _is_loopback_url(url: str) -> bool:
    raw = (url or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw if "://" in raw else f"http://{raw}")
    host = (parsed.hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def parent_scan_url(exam: PrintExam, request=None) -> str:
    path = f"/optik/{exam.public_token}/"
    base = (exam.public_base_url or "").strip().rstrip("/")
    if base and not _is_loopback_url(base):
        return f"{base}{path}"
    if request is not None:
        absolute = request.build_absolute_uri(path)
        if not _is_loopback_url(absolute):
            return absolute
    phone = _phone_base_url()
    if phone:
        return f"{phone}{path}"
    if base:
        return f"{base}{path}"
    if request is not None:
        return request.build_absolute_uri(path)
    return path


@transaction.atomic
def replace_exam_questions(exam: PrintExam, public_ids: list[str]) -> int:
    """Soru sırasını 1…n yeniden numaralandır. Mükerrer id atlanır, anahtar soruyu izler."""
    seen: set[str] = set()
    ordered: list[str] = []
    for pid in public_ids:
        pid = (pid or "").strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        ordered.append(pid)
    old_items = list(PrintExamItem.objects.filter(exam=exam))
    previous_added = {item.question_id: item.added_at for item in old_items}
    carried = letters_by_question(exam, old_items)
    # Denemedeki soru sonradan yayından kalksa da yerinde kalır.
    by_id = {
        q.public_id: q
        for q in Question.objects.filter(
            Q(is_published=True) | Q(pk__in=list(previous_added)),
            public_id__in=ordered,
            topic__subject__content_bank=bank_for_grade(exam.grade),
        )
    }
    from .week_lock import filter_questions, package_of

    if package_of(exam):
        by_id = {q.public_id: q for q in filter_questions(exam, by_id.values())}
    PrintExamItem.objects.filter(exam=exam).delete()
    n = 0
    for pid in ordered:
        q = by_id.get(pid)
        if q is None:
            continue
        n += 1
        item = PrintExamItem.objects.create(exam=exam, question=q, number=n)
        kept = previous_added.get(q.id)
        if kept is not None:
            PrintExamItem.objects.filter(pk=item.pk).update(added_at=kept)
    remap_key(exam, carried, bool(old_items))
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


def _stem_parts(q: Question) -> tuple[str, str]:
    top = (q.stem or "").strip()
    bot = (getattr(q, "stem_below", "") or "").strip()
    if bot:
        return top, bot
    if (q.image or getattr(q, "image_2", None)) and q.stem_image_position == "above":
        return "", top
    return top, ""


def question_print_row(
    q: Question,
    *,
    display_number: int = 1,
    scenario_stem: str = "",
) -> dict:
    """Tek sorunun kitapçık satırı — baskı önizlemesi ile aynı alanlar."""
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
    layout = (
        "table"
        if q.option_table in (Question.OPTION_TABLE_DUAL, Question.OPTION_TABLE_TRIPLE)
        else option_layout(
            [opt["text"] for opt in options],
            visual=bool(q.options_are_images),
        )
    )
    from .layout import question_image_box, question_image_side

    stem_above, stem_below = _stem_parts(q)
    from .pdf_math_marks import normalize_math_marks

    stem_above = normalize_math_marks(stem_above)
    stem_below = normalize_math_marks(stem_below)
    has_img = bool(q.image)
    has_img_2 = bool(getattr(q, "image_2", None))
    return {
        "number": display_number,
        "display_number": display_number,
        "question": q,
        "subject": q.topic.subject.name,
        "subject_slug": q.topic.subject.slug,
        "topic": q.topic.name,
        "scenario_stem": scenario_stem,
        "stem_above": stem_above,
        "stem_below": stem_below,
        "options": options,
        "is_visual": q.options_are_images,
        "option_layout": layout,
        "compact_options": layout == "row",
        "table_mode": q.option_table,
        "figure_svg": figure,
        "has_image": has_img,
        "has_image_2": has_img_2,
        "has_any_image": has_img or has_img_2,
        "image_box": question_image_box(q, "image"),
        "image_2_box": question_image_box(q, "image_2"),
        "image_side": question_image_side(q),
        "map_uri": map_uri,
    }


def booklet_questions(exam: PrintExam, kind: str = "A") -> list[dict]:
    from .assemble import ordered_items_for_booklet

    from .layout import image_box_key, image_box_map, nudge_map

    items = ordered_items_for_booklet(exam, kind)
    nudges = nudge_map(exam, kind)
    img_boxes = image_box_map(exam, kind)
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
        subject_name = q.topic.subject.name
        if subject_name != last_subject:
            local_no = 0
            last_subject = subject_name
        local_no += 1
        row = question_print_row(
            q, display_number=local_no, scenario_stem=scenario_stem
        )
        row["number"] = print_no
        row["item_number"] = item.number
        row["nudge_mm"] = nudges.get(q.public_id, 0)
        row["image_box"] = img_boxes.get(image_box_key(q.public_id, "image")) or row["image_box"]
        row["image_2_box"] = img_boxes.get(image_box_key(q.public_id, "image_2")) or row["image_2_box"]
        rows.append(row)
    return rows


def subject_groups_for_exam(
    exam: PrintExam, kind: str = "A"
) -> list[tuple[str, list[int]]]:
    """Ders sütunları — kitapçıktaki deneme ders sırası."""
    from .assemble import ordered_items_for_booklet

    buckets: dict[str, dict] = {}
    appearance: list[str] = []
    for print_no, item in enumerate(ordered_items_for_booklet(exam, kind), start=1):
        subj = item.question.topic.subject
        row = buckets.get(subj.slug)
        if row is None:
            row = {"name": subj.name, "slug": subj.slug, "numbers": []}
            buckets[subj.slug] = row
            appearance.append(subj.slug)
        row["numbers"].append(print_no)
    return [(buckets[slug]["name"], buckets[slug]["numbers"]) for slug in appearance]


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
