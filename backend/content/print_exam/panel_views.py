"""Panel — İlkokul fiziki deneme kitapçığı."""

from __future__ import annotations

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from content.models import PrintExam, PrintExamItem
from content.ocr_gemini import gemini_configured

from . import form_sync
from .answer_key import letter_for
from .exam_guard import (
    ORDER_LOCK_MESSAGE,
    hold_locked_order,
    lock_snapshot,
    missing_answers,
    missing_answers_message,
    order_locked,
)
from .key_upload import printed_key_text
from .assemble import (
    autofill_question_ids,
    drop_excluded_subject_ids,
    drop_questions_used_in_exams,
    exclude_exam_ids_for_exam,
    exclude_exam_ids_from_post,
    included_subjects_for_exam,
    included_subjects_from_post,
    prior_exams_for_form,
    normalize_included_subjects,
    normalize_subject_order,
    replace_questions_preserving_key,
    restore_canonical_a_ids,
    subject_cards,
    subject_order_for_exam,
    subject_order_rows,
)
from .bank import (
    ensure_grade_curriculum,
    ilkokul_questions,
    ilkokul_subjects,
    panel_grade,
)
from .booklet import (
    booklet_questions,
    new_print_exam_token,
    optical_svg_for,
    parent_scan_url,
)
from .constants import DEFAULT_DURATION_MINUTES, GRADE_CHOICES, MAX_QUESTIONS
from .cover import resolved_cover
from .delivery import apply_delivery_mode, delivery_name
from .difficulty import mix_report_for_exam, mix_report_for_ids, mix_summary
from .cover_art import render_back_image, render_cover_image
from .float_images import floats_by_page
from .mix_profiles import profile_for_exam, profile_percents
from .package_build import exam_package_info
from .print_dpi import prepare_cover_upload_300dpi, prepare_question_image_300dpi
from .print_options import print_options_from_post, resolved_print_options
from .qr import base_url_fits, qr_svg
from .scan_admin import scan_page
from .sheets import booklet_sheet_plan, decorate_question_pages
from .week_lock import PACKAGE_KEY, filter_questions, lock_message, package_of, split_ids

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
        grade = int(request.POST.get("grade") or 4)
    except (TypeError, ValueError):
        grade = 4
    package = package_of(obj)
    if not package:
        obj.grade = grade if grade in {c[0] for c in GRADE_CHOICES} else 4
    if "classroom" in request.POST:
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
    if request.POST.get("print_options_present") == "1":
        previous = obj.print_options if isinstance(obj.print_options, dict) else {}
        obj.print_options = print_options_from_post(request.POST, obj.grade)
        if package:
            obj.print_options[PACKAGE_KEY] = package
        hidden = previous.get("hidden_images")
        if isinstance(hidden, list):
            obj.print_options["hidden_images"] = hidden
        layout = previous.get("question_layout")
        if isinstance(layout, dict):
            obj.print_options["question_layout"] = layout
        if "include_watermark" in previous:
            obj.print_options["include_watermark"] = bool(previous.get("include_watermark"))
        else:
            obj.print_options["include_watermark"] = True
        prev_order = previous.get("subject_order")
        if "subject_order" not in request.POST and prev_order:
            from .assemble import normalize_subject_slugs

            obj.print_options["subject_order"] = normalize_subject_slugs(
                prev_order, obj.grade
            )
        included = included_subjects_from_post(request.POST, obj.grade)
        if included is None:
            if "included_subjects" in previous:
                obj.print_options["included_subjects"] = normalize_included_subjects(
                    previous.get("included_subjects"), obj.grade
                )
            else:
                obj.print_options["included_subjects"] = included_subjects_for_exam(obj)
        else:
            obj.print_options["included_subjects"] = included
        from .assemble import subject_counts_for_exam, subject_counts_from_post

        counts = subject_counts_from_post(request.POST, obj.grade)
        if counts is None:
            counts = subject_counts_for_exam(
                type("Prev", (), {"print_options": previous, "grade": obj.grade})()
            )
        obj.print_options["subject_counts"] = counts
        excluded = exclude_exam_ids_from_post(request.POST, obj)
        if excluded is None:
            excluded = exclude_exam_ids_for_exam(
                type("Prev", (), {"print_options": previous, "pk": obj.pk})()
            )
        obj.print_options["exclude_exam_ids"] = excluded
    else:
        from .assemble import subject_counts_from_post

        counts = subject_counts_from_post(request.POST, obj.grade)
        excluded = exclude_exam_ids_from_post(request.POST, obj)
        if counts is not None or excluded is not None:
            opts = dict(obj.print_options) if isinstance(obj.print_options, dict) else {}
            if counts is not None:
                opts["subject_counts"] = counts
            if excluded is not None:
                opts["exclude_exam_ids"] = excluded
            obj.print_options = opts
    base_url = (request.POST.get("public_base_url") or "").strip()[:200]
    if base_url_fits(base_url):
        obj.public_base_url = base_url
    else:
        messages.error(request, "Veli karekod adresi çok uzun; önceki adres korundu.")
    logo = request.FILES.get("optical_logo")
    if logo:
        obj.optical_logo = prepare_question_image_300dpi(logo, min_px=600)
    elif request.POST.get("clear_optical_logo") == "1":
        obj.optical_logo = None
    front = request.FILES.get("front_cover_image")
    if front:
        obj.front_cover_image = prepare_cover_upload_300dpi(front)
    elif request.POST.get("clear_front_cover_image") == "1":
        obj.front_cover_image = None
    back = request.FILES.get("back_cover_image")
    if back:
        obj.back_cover_image = prepare_cover_upload_300dpi(back)
    elif request.POST.get("clear_back_cover_image") == "1":
        obj.back_cover_image = None
    return obj


@login_required
@staff_required
def panel_print_exam_list(request: HttpRequest) -> HttpResponse:
    grade = panel_grade(request)
    ensure_grade_curriculum(grade)
    exams_qs = PrintExam.objects.all()
    if grade == 3:
        exams_qs = exams_qs.filter(grade=3)
    else:
        exams_qs = exams_qs.exclude(grade=3)
    exams = list(exams_qs[:80])
    for exam in exams:
        exam.watermark_on = bool(resolved_print_options(exam).get("include_watermark"))
        exam.package = package_of(exam)
    title = "3. sınıf fiziki deneme" if grade == 3 else "İlkokul fiziki deneme"
    return render(
        request,
        "panel/print_exam_list.html",
        {
            "page_title": title,
            "exams": exams,
            "question_count": ilkokul_questions(grade).count(),
            "preview_exam": next((e for e in exams if e.question_count), None),
            "gemini_ok": gemini_configured(),
            "ilkokul_grade": grade,
            "sinif_qs": "?sinif=3" if grade == 3 else "",
        },
    )


@login_required
@staff_required
def panel_print_exam_edit(request: HttpRequest, exam_id: int | None = None) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id) if exam_id else None
    posted_ids = None
    if request.method == "POST":
        action = (request.POST.get("action") or "save").strip()
        previous_opts = resolved_print_options(exam) if exam and exam.pk else {}
        previous_kind = previous_opts.get("booklet_kind") or "A"
        previous_ab = bool(previous_opts.get("make_ab_booklets"))
        previous_grade = int(exam.grade or 4) if exam and exam.pk else None
        snap = lock_snapshot(exam)
        saved = form_sync.saved_copy(exam)
        exam = _exam_from_post(request, exam)
        raw_ids = form_sync.form_ids(exam, request.POST, _parse_ids(request.POST.get("question_ids") or ""))
        grade_changed = previous_grade is not None and (3 if previous_grade == 3 else 4) != (
            3 if int(exam.grade or 4) == 3 else 4
        )
        if snap:
            tried = hold_locked_order(exam, snap, action, raw_ids)
            if exam.title:
                exam.save()
                if tried:
                    messages.error(request, "Diğer ayarlar kaydedildi. " + ORDER_LOCK_MESSAGE)
                else:
                    messages.success(request, "Kaydedildi.")
                return redirect("panel_print_exam_edit", exam_id=exam.pk)
        elif grade_changed:
            opts = dict(exam.print_options) if isinstance(exam.print_options, dict) else {}
            for key in ("subject_order", "included_subjects", "subject_counts", "exclude_exam_ids"):
                opts.pop(key, None)
            exam.print_options = opts
        if grade_changed:
            raw_ids = form_sync.usable_ids(exam, raw_ids)
        if not exam.title:
            messages.error(request, "Deneme adı gerekli.")
        else:
            if action in {"autofill", "autofill_all"}:
                exam.save()
                slug = (request.POST.get("autofill_subject") or "").strip() or None
                if action == "autofill_all":
                    slug = None
                chosen = None
                if grade_changed or form_sync.has_base(request.POST):
                    chosen = form_sync.usable_ids(exam, raw_ids)
                ids = autofill_question_ids(exam, slug, "A", chosen)
                n = replace_questions_preserving_key(exam, ids)
                messages.success(request, f"Havuzdan dolduruldu · {n} soru.")
                report = mix_report_for_ids(ids, profile_for_exam(exam))
                if ids and not report["ok"]:
                    messages.error(
                        request,
                        report["message"].replace(
                            "Deneme kaydedilmedi. ",
                            "Sorular dolduruldu ama dağılım uymuyor. ",
                        ),
                    )
                return redirect("panel_print_exam_edit", exam_id=exam.pk)
            order = subject_order_for_exam(exam)
            ids = drop_questions_used_in_exams(
                drop_excluded_subject_ids(
                    normalize_subject_order(
                        raw_ids, order
                    ),
                    included_subjects_for_exam(exam),
                ),
                exclude_exam_ids_for_exam(exam),
            )
            if previous_kind == "B" and not previous_ab:
                ids = restore_canonical_a_ids(ids, previous_kind, order)
            ids, locked = split_ids(exam, ids)
            if locked:
                messages.error(request, lock_message(exam, len(locked)))
            report = mix_report_for_ids(ids, profile_for_exam(exam))
            if ids and not report["ok"]:
                messages.error(request, report["message"])
                if request.FILES:
                    messages.error(request, "Yüklediğiniz görseller kaydedilmedi; yeniden seçin.")
                form_sync.discard_unsaved(exam, saved)
                posted_ids = ids
            else:
                exam.save()
                dropped = len(form_sync.stored_ids(exam)) if grade_changed else 0
                if ids:
                    n = replace_questions_preserving_key(exam, ids)
                    messages.success(request, f"Kaydedildi · {n} soru numaralandı.")
                elif dropped or (form_sync.has_base(request.POST) and form_sync.stored_ids(exam)):
                    replace_questions_preserving_key(exam, [])
                    messages.success(request, "Kaydedildi · denemede soru kalmadı.")
                else:
                    messages.success(request, "Kaydedildi.")
                if dropped:
                    messages.success(request, f"Sınıf değiştiği için önceki sınıfın {dropped} sorusu çıkarıldı.")
                if action == "save":
                    return redirect("panel_print_exam_edit", exam_id=exam.pk)
    if exam and exam.pk:
        class_choice = int(exam.grade or 4)
    else:
        raw_class = (request.POST.get("grade") or request.GET.get("sinif") or "").strip()
        try:
            class_choice = int(raw_class) if raw_class else 4
        except (TypeError, ValueError):
            class_choice = 4
        if class_choice not in {1, 2, 3, 4}:
            class_choice = 4
    grade = 3 if class_choice == 3 else 4
    if exam is None:
        exam = PrintExam(grade=class_choice)
    elif not exam.pk:
        exam.grade = class_choice
    ensure_grade_curriculum(grade)
    subjects = ilkokul_subjects(grade).prefetch_related("topics")
    selected = []
    if exam and exam.pk:
        selected = list(
            PrintExamItem.objects.filter(exam=exam)
            .select_related("question", "question__topic", "question__topic__subject")
            .order_by("number")
        )
    pool = (
        ilkokul_questions(grade)
        .filter(is_published=True)
        .order_by("topic__subject__sort_order", "topic__sort_order", "id")[:400]
    )
    if package_of(exam):
        pool = filter_questions(exam, pool)
    selected_ids = {row.question.public_id for row in selected}
    posted_id_text = ""
    if request.method == "POST" and posted_ids is not None:
        selected_ids = set(posted_ids)
        selected = []
        posted_id_text = "\n".join(posted_ids)
    if selected_ids:
        mix = mix_report_for_ids(list(selected_ids), profile_for_exam(exam))
    elif exam and exam.pk:
        mix = mix_report_for_exam(exam)
    else:
        mix = mix_report_for_ids([], profile_for_exam(exam))
    return render(
        request,
        "panel/print_exam_form.html",
        {
            "page_title": exam.title if exam and exam.pk else (
                "Yeni 3. sınıf deneme" if grade == 3 else "Yeni fiziki deneme"
            ),
            "exam": exam,
            "grades": [c for c in GRADE_CHOICES if c[0] == exam.grade] if package_of(exam) else GRADE_CHOICES,
            "package": exam_package_info(exam) if exam.pk else None,
            "mix_shares": ",".join(str(n) for n in profile_percents(profile_for_exam(exam))),
            "ilkokul_grade": grade,
            "sinif_qs": f"?sinif={class_choice}" if class_choice == 3 else "",
            "selected": selected,
            "pool": pool,
            "selected_ids": selected_ids,
            "posted_id_text": posted_id_text,
            **form_sync.form_context(exam, request),
            "subjects": subjects,
            "subject_order": subject_order_rows(exam),
            "subject_order_value": ",".join(subject_order_for_exam(exam)),
            "subject_cards": subject_cards(
                exam,
                list(selected_ids) if request.method == "POST" and posted_ids is not None else None,
            ),
            "prior_exams": prior_exams_for_form(exam, grade),
            "exclude_exam_ids": set(exclude_exam_ids_for_exam(exam)),
            "mix_summary": mix_summary(mix),
            "mix_ok": mix["ok"],
            "mix_message": mix["message"],
            "print_options": resolved_print_options(exam),
            "scan_url": parent_scan_url(exam, request) if exam and exam.pk else "",
            **scan_page(exam, request),
            "answer_key_text": printed_key_text(exam) if exam and exam.pk else "",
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
    delivery_mode = apply_delivery_mode(request.GET.get("teslim") or "", options)
    if order_locked(exam):
        options["auto_pack"] = False
    kind = (request.GET.get("kitapcik") or "A").strip().upper()
    if not options.get("make_ab_booklets") or kind != "B":
        kind = "A"
    rows = [] if delivery_mode == "optik" else booklet_questions(exam, kind)
    raw_pages, blank_n, _sheet_total = booklet_sheet_plan(rows)
    # Optik form ön kapağın arkasında (2. sayfa); sorular ondan sonra başlar.
    first_page_no = 3 if options["include_optical"] else 2
    question_pages = (
        [] if delivery_mode == "optik" else decorate_question_pages(raw_pages, first_page_no)
    )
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
            full_stem = "\n\n".join(
                p for p in [row["question"].stem, getattr(row["question"], "stem_below", "")] if p
            )
            solution_rows.append(
                {
                    "subject": row["subject"],
                    "number": row["display_number"],
                    "stem": full_stem,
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
    from .layout import packed_signature
    from .pack import order_signature

    current_order_sig = order_signature(
        [row["question"].public_id for row in rows]
    )
    packed_order_sig = packed_signature(exam, kind)
    return render(
        request,
        "panel/print_exam_booklet.html",
        {
            "page_title": exam.title,
            "exam": exam,
            "ilkokul_grade": 3 if int(exam.grade or 4) == 3 else 4,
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
            "delivery_mode": delivery_mode,
            "delivery_name": delivery_name(exam) if delivery_mode else "",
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
            "current_order_sig": current_order_sig,
            "packed_order_sig": packed_order_sig,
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
@require_POST
def panel_print_exam_watermark(request: HttpRequest, exam_id: int) -> JsonResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    stored = dict(exam.print_options) if isinstance(exam.print_options, dict) else {}
    stored["include_watermark"] = request.POST.get("include_watermark") == "1"
    exam.print_options = stored
    exam.save(update_fields=["print_options", "updated_at"])
    return JsonResponse({"ok": True, "include_watermark": stored["include_watermark"]})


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
def panel_print_exam_back(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    payload, content_type = render_back_image(exam)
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
    _open, locked = split_ids(
        exam, list(exam.items.values_list("question__public_id", flat=True))
    )
    if locked:
        messages.error(
            request,
            f"Deneme yayınlanmadı. {len(locked)} soru fasikülün hafta kapsamı dışında. "
            "Otomatik doldurma bu soruları çıkarır.",
        )
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    missing = missing_answers(exam)
    if missing:
        messages.error(request, "Deneme yayınlanmadı. " + missing_answers_message(missing))
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    report = mix_report_for_exam(exam)
    if not report["ok"]:
        messages.error(request, report["message"].replace("Deneme kaydedilmedi. ", "Deneme yayınlanmadı. "))
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    exam.is_published = True
    exam.save(update_fields=["is_published", "updated_at"])
    messages.success(request, "Yayında — veli karekodu çalışır. Soru sırası kilitlendi.")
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
    grade = 3 if int(exam.grade or 4) == 3 else 4
    exam.delete()
    messages.success(request, "Deneme silindi.")
    url = reverse("panel_print_exam_list")
    if grade == 3:
        return redirect(f"{url}?sinif=3")
    return redirect(url)
