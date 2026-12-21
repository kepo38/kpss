"""Panel — İlkokul fiziki deneme kitapçığı."""

from __future__ import annotations

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from content.models import PrintExam, PrintExamItem
from content.ocr_gemini import gemini_configured

from .answer_key import compact_answer_key, letter_for
from .assemble import (
    autofill_question_ids,
    normalize_subject_order,
    replace_questions_preserving_key,
    restore_canonical_a_ids,
    subject_cards,
)
from .bank import ensure_ilkokul_curriculum, ilkokul_questions, ilkokul_subjects
from .booklet import (
    booklet_questions,
    new_print_exam_token,
    optical_svg_for,
    parent_scan_url,
)
from .constants import DEFAULT_DURATION_MINUTES, GRADE_CHOICES, MAX_QUESTIONS
from .cover import back_cover_form_rows, cover_form_rows, cover_from_post, resolved_cover
from .cover_art import render_cover_image
from .float_images import floats_by_page
from .print_options import print_options_from_post, resolved_print_options
from .qr import qr_svg
from .sheets import booklet_sheet_plan, decorate_question_pages

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _parse_ids(raw: str) -> list[str]:
    parts: list[str] = []
    for line in (raw or "").replace(",", "\n").splitlines():
        for token in line.split():
            t = token.strip()
            if t:
                parts.append(t)
    return parts[:MAX_QUESTIONS]


def _exam_from_post(request: HttpRequest, item: PrintExam | None) -> PrintExam:
    obj = item or PrintExam()
    if not obj.public_token:
        obj.public_token = new_print_exam_token()
    obj.title = (request.POST.get("title") or "").strip()[:200]
    obj.school_name = (request.POST.get("school_name") or "").strip()[:160]
    try:
        grade = int(request.POST.get("grade") or 3)
    except (TypeError, ValueError):
        grade = 3
    obj.grade = grade if grade in {c[0] for c in GRADE_CHOICES} else 3
    obj.classroom = (request.POST.get("classroom") or "").strip()[:32]
    date_raw = (request.POST.get("exam_date") or "").strip()
    obj.exam_date = parse_date(date_raw) if date_raw else None
    try:
        obj.duration_minutes = max(
            10, int(request.POST.get("duration_minutes") or DEFAULT_DURATION_MINUTES)
        )
    except (TypeError, ValueError):
        obj.duration_minutes = DEFAULT_DURATION_MINUTES
    obj.instruction = (request.POST.get("instruction") or "").strip()
    obj.cover = cover_from_post(request.POST)
    if request.POST.get("print_options_present") == "1":
        previous = obj.print_options if isinstance(obj.print_options, dict) else {}
        obj.print_options = print_options_from_post(request.POST)
        hidden = previous.get("hidden_images")
        if isinstance(hidden, list):
            obj.print_options["hidden_images"] = hidden
        layout = previous.get("question_layout")
        if isinstance(layout, dict):
            obj.print_options["question_layout"] = layout
    obj.public_base_url = (request.POST.get("public_base_url") or "").strip()[:200]
    logo = request.FILES.get("optical_logo")
    if logo:
        obj.optical_logo = logo
    elif request.POST.get("clear_optical_logo") == "1":
        obj.optical_logo = None
    return obj


@login_required
@staff_required
def panel_print_exam_list(request: HttpRequest) -> HttpResponse:
    ensure_ilkokul_curriculum()
    exams = list(PrintExam.objects.all()[:80])
    return render(
        request,
        "panel/print_exam_list.html",
        {
            "page_title": "İlkokul fiziki deneme",
            "exams": exams,
            "question_count": ilkokul_questions().count(),
            "preview_exam": next((e for e in exams if e.question_count), None),
            "gemini_ok": gemini_configured(),
        },
    )


@login_required
@staff_required
def panel_print_exam_edit(request: HttpRequest, exam_id: int | None = None) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id) if exam_id else None
    if request.method == "POST":
        action = (request.POST.get("action") or "save").strip()
        previous_opts = resolved_print_options(exam) if exam and exam.pk else {}
        previous_kind = previous_opts.get("booklet_kind") or "A"
        previous_ab = bool(previous_opts.get("make_ab_booklets"))
        exam = _exam_from_post(request, exam)
        if not exam.title:
            messages.error(request, "Deneme adı gerekli.")
        else:
            exam.save()
            if action in {"autofill", "autofill_all"}:
                slug = (request.POST.get("autofill_subject") or "").strip() or None
                if action == "autofill_all":
                    slug = None
                ids = autofill_question_ids(exam, slug, "A")
                n = replace_questions_preserving_key(exam, ids)
                messages.success(request, f"Havuzdan dolduruldu · {n} soru.")
                return redirect("panel_print_exam_edit", exam_id=exam.pk)
            ids = normalize_subject_order(_parse_ids(request.POST.get("question_ids") or ""))
            if previous_kind == "B" and not previous_ab:
                ids = restore_canonical_a_ids(ids, previous_kind)
            if ids:
                n = replace_questions_preserving_key(exam, ids)
                messages.success(request, f"Kaydedildi · {n} soru numaralandı.")
            else:
                messages.success(request, "Kaydedildi.")
            if action == "save":
                return redirect("panel_print_exam_edit", exam_id=exam.pk)
    ensure_ilkokul_curriculum()
    subjects = ilkokul_subjects().prefetch_related("topics")
    selected = []
    if exam and exam.pk:
        selected = list(
            PrintExamItem.objects.filter(exam=exam)
            .select_related("question", "question__topic", "question__topic__subject")
            .order_by("number")
        )
    pool = (
        ilkokul_questions()
        .filter(is_published=True)
        .order_by("topic__subject__sort_order", "topic__sort_order", "id")[:400]
    )
    selected_ids = {row.question.public_id for row in selected}
    return render(
        request,
        "panel/print_exam_form.html",
        {
            "page_title": exam.title if exam and exam.pk else "Yeni fiziki deneme",
            "exam": exam,
            "grades": GRADE_CHOICES,
            "selected": selected,
            "pool": pool,
            "selected_ids": selected_ids,
            "subjects": subjects,
            "subject_cards": subject_cards(exam),
            "print_options": resolved_print_options(exam),
            "scan_url": parent_scan_url(exam, request) if exam and exam.pk else "",
            "scans": exam.scans.all()[:40] if exam and exam.pk else [],
            "cover_fields": cover_form_rows(exam),
            "back_cover_fields": back_cover_form_rows(exam),
            "answer_key_text": compact_answer_key(
                exam.answer_key if exam and exam.pk else {},
                exam.question_count if exam and exam.pk else 0,
            ),
            "gemini_ok": gemini_configured(),
            "max_questions": MAX_QUESTIONS,
            "topics": [t for s in subjects for t in s.topics.all() if t.is_active],
        },
    )


@login_required
@staff_required
@xframe_options_sameorigin
def panel_print_exam_booklet(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    options = resolved_print_options(exam)
    kind = (request.GET.get("kitapcik") or "A").strip().upper()
    if not options.get("make_ab_booklets") or kind != "B":
        kind = "A"
    rows = booklet_questions(exam, kind)
    raw_pages, blank_n, _sheet_total = booklet_sheet_plan(rows)
    question_pages = decorate_question_pages(raw_pages)
    scan_url = parent_scan_url(exam, request)
    key_rows = []
    solution_rows = []
    if options["include_answer_key"] or options["include_solutions"]:
        for row in rows:
            letter = letter_for(
                exam, row.get("item_number") or row["number"], row["question"].correct_option
            )
            key_rows.append(
                {
                    "subject": row["subject"],
                    "number": row["display_number"],
                    "letter": letter or "—",
                }
            )
            solution_rows.append(
                {
                    "subject": row["subject"],
                    "number": row["display_number"],
                    "stem": row["question"].stem,
                    "letter": letter or "—",
                    "solution": row["question"].solution,
                }
            )
    float_map = floats_by_page(exam, kind)
    for i, page in enumerate(question_pages, start=1):
        page["page_key"] = f"q-{i}"
        page["float_images"] = float_map.get(page["page_key"], [])
    key_pages = (
        [
            {
                "rows": key_rows[i : i + 30],
                "page_key": f"key-{n}",
                "float_images": float_map.get(f"key-{n}", []),
            }
            for n, i in enumerate(range(0, len(key_rows), 30), start=1)
        ]
        if options["include_answer_key"]
        else []
    )
    solution_pages = (
        [
            {
                "rows": solution_rows[i : i + 4],
                "page_key": f"sol-{n}",
                "float_images": float_map.get(f"sol-{n}", []),
            }
            for n, i in enumerate(range(0, len(solution_rows), 4), start=1)
        ]
        if options["include_solutions"]
        else []
    )
    sheet_total = len(question_pages)
    if options["include_front_cover"]:
        sheet_total += 1
    if options["include_optical"]:
        sheet_total += 1
    if options["include_back_cover"]:
        sheet_total += 1
    sheet_total += len(key_pages) + len(solution_pages)
    logo_href = ""
    if options["include_optical_logo"] and exam.optical_logo:
        logo_href = exam.optical_logo.url
    return render(
        request,
        "panel/print_exam_booklet.html",
        {
            "page_title": exam.title,
            "exam": exam,
            "rows": rows,
            "question_pages": question_pages,
            "blank_pages": range(blank_n),
            "sheet_total": sheet_total,
            "cover": resolved_cover(exam),
            "cover_qr": qr_svg(scan_url, module_mm=0.28) if scan_url else "",
            "optical_svg": optical_svg_for(
                exam,
                request,
                logo_href=logo_href,
                booklet_kind=kind if options.get("make_ab_booklets") else "",
            ),
            "scan_url": scan_url,
            "print_options": options,
            "booklet_kind": kind,
            "key_pages": key_pages,
            "solution_pages": solution_pages,
            "cover_floats": float_map.get("cover", []),
            "optical_floats": float_map.get("optical", []),
            "hidden_images_json": json.dumps(
                exam.print_options.get("hidden_images")
                if isinstance(exam.print_options, dict)
                and isinstance(exam.print_options.get("hidden_images"), list)
                else []
            ),
            "back_floats": float_map.get("back", []),
        },
    )


@login_required
@staff_required
@require_POST
def panel_print_exam_ab_option(request: HttpRequest, exam_id: int) -> JsonResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    stored = dict(exam.print_options) if isinstance(exam.print_options, dict) else {}
    stored["make_ab_booklets"] = request.POST.get("make_ab_booklets") == "1"
    exam.print_options = stored
    exam.save(update_fields=["print_options", "updated_at"])
    return JsonResponse({"ok": True, "make_ab_booklets": stored["make_ab_booklets"]})


@login_required
@staff_required
def panel_print_exam_cover(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    options = resolved_print_options(exam)
    kind = (request.GET.get("kitapcik") or "A").strip().upper()
    if not options.get("make_ab_booklets") or kind != "B":
        kind = "A"
    payload, content_type = render_cover_image(exam, kind)
    response = HttpResponse(payload, content_type=content_type)
    response["Cache-Control"] = "no-store"
    return response


@login_required
@staff_required
@require_POST
def panel_print_exam_publish(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    if exam.question_count < 1:
        messages.error(request, "Yayın için en az bir yayınlı soru gerekli.")
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    exam.is_published = True
    exam.save(update_fields=["is_published", "updated_at"])
    messages.success(request, "Yayında — veli karekodu çalışır.")
    return redirect("panel_print_exam_edit", exam_id=exam.pk)


@login_required
@staff_required
@require_POST
def panel_print_exam_unpublish(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    exam.is_published = False
    exam.save(update_fields=["is_published", "updated_at"])
    messages.success(request, "Yayından alındı.")
    return redirect("panel_print_exam_edit", exam_id=exam.pk)


@login_required
@staff_required
@require_POST
def panel_print_exam_delete(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    exam.delete()
    messages.success(request, "Deneme silindi.")
    return redirect("panel_print_exam_list")
