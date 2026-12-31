"""İlkokul soru havuzu — KPSS manuel/OCR ekranından ayrı."""

from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from content.models import PrintExam, PrintExamItem, Question, Subject, Topic

from content.ocr_gemini import gemini_configured

from .assemble import (
    normalize_subject_order,
    subject_is_included,
    replace_questions_preserving_key,
    subject_order_for_exam,
)
from .bank import (
    bank_for_grade,
    ensure_grade_curriculum,
    grade_for_bank,
    ilkokul_questions,
    ilkokul_seed_topic_slugs,
    ilkokul_subjects,
    panel_grade,
    subtopics_for_topic_slug,
)
from .booklet import question_print_row
from .exam_guard import ORDER_LOCK_MESSAGE, order_locked, subject_move_block, usage_block_message
from .constants import MAX_QUESTIONS, OPTIONS
from .figure_views import figure_preview_uri
from .skill_tag import apply_skill_tag_post, pool_skill_filter, skill_tag_checked
from .float_images import validate_upload
from .layout import set_question_image_box, set_question_image_side
from .print_dpi import prepare_question_image_300dpi, whiten_field_file_300dpi

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _attach_pool_usage(questions: list[Question]) -> None:
    ids = [q.id for q in questions]
    uses: dict[int, list[dict[str, int | str]]] = {qid: [] for qid in ids}
    if ids:
        rows = (
            PrintExamItem.objects.filter(question_id__in=ids)
            .values("question_id", "exam_id", "exam__title")
            .annotate(used_n=Count("id"))
            .order_by("exam__title", "exam_id")
        )
        for row in rows:
            uses[row["question_id"]].append(
                {
                    "exam_id": row["exam_id"],
                    "title": row["exam__title"],
                    "used_n": row["used_n"],
                }
            )
    for question in questions:
        question.exam_uses = uses.get(question.id, [])
        question.exam_use_total = sum(int(item["used_n"]) for item in question.exam_uses)


def _sinif_qs(grade: int) -> str:
    return "?sinif=3" if grade == 3 else ""


def _pool_href(
    grade: int,
    subject_id: int | None = None,
    bolum: str = "",
    today_only: bool = False,
) -> str:
    parts: list[str] = []
    if grade == 3:
        parts.append("sinif=3")
    if subject_id:
        parts.append(f"subject={subject_id}")
        if bolum == "konu":
            parts.append("bolum=konu")
    if today_only:
        parts.append("gun=bugun")
    return f"?{'&'.join(parts)}" if parts else "?"


def _pool_redirect(
    subject_id: int | None = None, bolum: str = "", grade: int = 4
) -> HttpResponse:
    url = reverse("panel_print_exam_questions")
    parts: list[str] = []
    if grade == 3:
        parts.append("sinif=3")
    if subject_id:
        parts.append(f"subject={subject_id}")
        if bolum == "konu":
            parts.append("bolum=konu")
    if parts:
        return redirect(f"{url}?{'&'.join(parts)}")
    return redirect(url)


def _ilkokul_topic(topic_id: int) -> Topic | None:
    return (
        Topic.objects.filter(
            pk=topic_id,
            is_active=True,
            subject__content_bank__in=Subject.ILKOKUL_BANKS,
        )
        .select_related("subject")
        .first()
    )


def _topic_for_subject_choice(subject_id: int, topic_id: int) -> Topic | None:
    """Seçilen dersin müfredat konusu."""
    if not subject_id or not topic_id:
        return None
    return Topic.objects.filter(
        pk=topic_id,
        subject_id=subject_id,
        is_active=True,
        subject__is_active=True,
        subject__content_bank__in=Subject.ILKOKUL_BANKS,
    ).first()


def _raster_image_error(upload) -> str:
    err = validate_upload(upload)
    if err:
        return err
    name = (getattr(upload, "name", "") or "").lower()
    ctype = (getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
    if name.endswith(".svg") or ctype == "image/svg+xml":
        return "Soru görseli PNG veya JPG olmalı."
    return ""


def _replace_question_file(
    question: Question, field: str, upload, *, process_300dpi: bool = True
) -> None:
    current = getattr(question, field)
    old_name = current.name if current else ""
    setattr(
        question,
        field,
        prepare_question_image_300dpi(upload) if process_300dpi else upload,
    )
    question.save(update_fields=[field])
    stored = getattr(question, field)
    if old_name and stored and old_name != stored.name:
        stored.storage.delete(old_name)
    _sync_visual_option_flag(question, field)


def _clear_question_file(question: Question, field: str) -> None:
    current = getattr(question, field)
    old_name = current.name if current else ""
    storage = current.storage if current else None
    setattr(question, field, "")
    question.save(update_fields=[field])
    if old_name and storage:
        storage.delete(old_name)
    _sync_visual_option_flag(question, field)


def _sync_visual_option_flag(question: Question, field: str = "") -> None:
    if field and not field.startswith("option_"):
        return
    visual = any(
        bool(getattr(question, f"option_{letter}_image", None))
        for letter in "abcd"
    )
    if question.options_are_images != visual:
        question.options_are_images = visual
        question.save(update_fields=["options_are_images"])


def _apply_question_post(
    request: HttpRequest, question: Question, topic: Topic, with_files: bool = True
) -> None:
    from content.option_table_detect import attach_optcols_marker, strip_optcols_marker

    question.topic = topic
    raw_stem = (request.POST.get("stem") or "").strip()
    opt_table = (request.POST.get("option_table") or Question.OPTION_TABLE_NONE).strip()
    if opt_table not in {
        Question.OPTION_TABLE_NONE,
        Question.OPTION_TABLE_DUAL,
        Question.OPTION_TABLE_TRIPLE,
    }:
        opt_table = Question.OPTION_TABLE_NONE
    question.option_table = opt_table
    if opt_table in {Question.OPTION_TABLE_DUAL, Question.OPTION_TABLE_TRIPLE}:
        col_n = 2 if opt_table == Question.OPTION_TABLE_DUAL else 3
        headers = [
            (request.POST.get(f"table_header_{i}") or "").strip()[:32]
            for i in range(1, col_n + 1)
        ]
        if any(headers):
            question.stem = attach_optcols_marker(raw_stem, headers)
        else:
            question.stem = raw_stem
    else:
        question.stem = strip_optcols_marker(raw_stem)
    question.stem_below = (request.POST.get("stem_below") or "").strip()
    allowed_subs = subtopics_for_topic_slug(topic.slug)
    posted_sub = (request.POST.get("subtopic") or "").strip()[:160]
    if allowed_subs and posted_sub in allowed_subs:
        question.subtopic = posted_sub
    elif posted_sub and not allowed_subs:
        question.subtopic = posted_sub
    else:
        question.subtopic = (topic.name or "")[:160]
    question.option_a = (request.POST.get("option_a") or "").strip()[:500]
    question.option_b = (request.POST.get("option_b") or "").strip()[:500]
    question.option_c = (request.POST.get("option_c") or "").strip()[:500]
    question.option_d = (request.POST.get("option_d") or "").strip()[:500]
    question.option_e = ""
    correct = (request.POST.get("correct_option") or "").strip().upper()
    question.correct_option = correct if correct in "ABCD" else ""
    question.solution = (request.POST.get("solution") or "").strip()
    question.is_published = request.POST.get("is_published") == "1"
    apply_skill_tag_post(request.POST, question)
    level = (request.POST.get("difficulty") or "").strip()
    if level in {
        Question.DIFFICULTY_EASY,
        Question.DIFFICULTY_MEDIUM,
        Question.DIFFICULTY_HARD,
    }:
        question.difficulty = level
    elif not question.pk:
        question.difficulty = Question.DIFFICULTY_MEDIUM
    if "stem_image_position" in request.POST:
        pos = (request.POST.get("stem_image_position") or "").strip().lower()
        question.stem_image_position = "above" if pos == "above" else "below"
    if "stem_image_side" in request.POST:
        from .layout import normalize_image_side

        stored = (
            dict(question.image_layout)
            if isinstance(question.image_layout, dict)
            else {}
        )
        side = normalize_image_side(request.POST.get("stem_image_side"))
        if side == "center":
            stored.pop("side", None)
        else:
            stored["side"] = side
        question.image_layout = stored
    if not with_files:
        return
    image = request.FILES.get("image")
    if image and not _raster_image_error(image):
        question.image = prepare_question_image_300dpi(image)
    image_2 = request.FILES.get("image_2")
    if image_2 and not _raster_image_error(image_2):
        question.image_2 = prepare_question_image_300dpi(image_2)
    sol_img = request.FILES.get("solution_image")
    if sol_img and not _raster_image_error(sol_img):
        question.solution_image = prepare_question_image_300dpi(sol_img)
    from content.option_image_crop import VISUAL_OPTION_PLACEHOLDER

    for letter in "abcd":
        upload = request.FILES.get(f"option_{letter}_image")
        if upload and not _raster_image_error(upload):
            setattr(
                question,
                f"option_{letter}_image",
                prepare_question_image_300dpi(upload),
            )
        image = getattr(question, f"option_{letter}_image", None)
        text = (getattr(question, f"option_{letter}") or "").strip()
        if image and not text:
            setattr(question, f"option_{letter}", VISUAL_OPTION_PLACEHOLDER)
    question.options_are_images = any(
        bool(getattr(question, f"option_{letter}_image", None)) for letter in "abcd"
    )


@login_required
@staff_required
def panel_print_exam_questions(request: HttpRequest) -> HttpResponse:
    grade = panel_grade(request)
    ensure_grade_curriculum(grade)
    qs = ilkokul_questions(grade).order_by("-id")
    subject_id = request.GET.get("subject") or ""
    selected_subject_id = int(subject_id) if subject_id.isdigit() else None
    pool_bolum = "konu" if request.GET.get("bolum") == "konu" else "soru"
    pool_today = request.GET.get("gun") == "bugun"
    if selected_subject_id:
        qs = qs.filter(topic__subject_id=selected_subject_id)
    today_count = qs.filter(created_at__date=timezone.localdate()).count()
    if pool_today:
        qs = qs.filter(created_at__date=timezone.localdate())
    subjects = list(
        ilkokul_subjects(grade).annotate(
            question_n=Count("topics__questions", distinct=True),
            used_n=Count(
                "topics__questions",
                filter=Q(topics__questions__print_exam_items__isnull=False),
                distinct=True,
            ),
            topic_n=Count(
                "topics",
                filter=Q(topics__is_active=True),
                distinct=True,
            ),
        )
    )
    pool_total = 0
    pool_used = 0
    for subject in subjects:
        subject.used_pct = (
            round(100 * subject.used_n / subject.question_n) if subject.question_n else 0
        )
        pool_total += subject.question_n
        pool_used += subject.used_n
        subject.pool_href = _pool_href(grade, subject.id, today_only=pool_today)
    pool_used_pct = round(100 * pool_used / pool_total) if pool_total else 0
    topics = []
    selected_subject = None
    if selected_subject_id:
        selected_subject = next(
            (subject for subject in subjects if subject.id == selected_subject_id),
            None,
        )
        topics = list(
            Topic.objects.filter(
                is_active=True,
                subject_id=selected_subject_id,
                subject__content_bank=bank_for_grade(grade),
            )
            .annotate(question_n=Count("questions"))
            .order_by("sort_order", "name")
        )
    qs, skill_ctx = pool_skill_filter(
        request,
        qs,
        {
            "pool_all_href": _pool_href(grade, selected_subject_id),
            "pool_today_href": _pool_href(grade, selected_subject_id, today_only=True),
            "pool_clear_href": _pool_href(grade, today_only=pool_today),
        },
        subjects,
        pool_today,
    )
    from .pool_paging import pool_page

    paging = pool_page(request, qs)
    _attach_pool_usage(paging["questions"])
    return render(
        request,
        "panel/print_exam_questions.html",
        {
            "page_title": "3. sınıf soru havuzu" if grade == 3 else "İlkokul soru havuzu",
            **paging,
            "subjects": subjects,
            "topics": topics,
            "selected_subject_id": selected_subject_id,
            "selected_subject": selected_subject,
            "pool_bolum": pool_bolum,
            "pool_today": pool_today,
            "today_count": today_count,
            "pool_all_href": _pool_href(grade, selected_subject_id),
            "pool_today_href": _pool_href(grade, selected_subject_id, today_only=True),
            "pool_clear_href": _pool_href(grade, today_only=pool_today),
            "pool_konu_href": _pool_href(
                grade, selected_subject_id, bolum="konu", today_only=pool_today
            ),
            "pool_soru_href": _pool_href(
                grade, selected_subject_id, today_only=pool_today
            ),
            "pool_question_total": ilkokul_questions(grade).count(),
            "ilkokul_grade": grade,
            "sinif_qs": _sinif_qs(grade),
            "pool_total": pool_total,
            "pool_used": pool_used,
            "pool_used_pct": pool_used_pct,
            "gemini_ok": gemini_configured(),
            **skill_ctx,
        },
    )


@login_required
@staff_required
def panel_print_exam_question_edit(
    request: HttpRequest, question_id: int | None = None
) -> HttpResponse:
    question = None
    if question_id:
        question = get_object_or_404(
            Question.objects.select_related("topic", "topic__subject"),
            pk=question_id,
            topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
        )
    posted_grade = (request.POST.get("sinif") or "").strip() if request.method == "POST" else ""
    if posted_grade in {"3", "4"}:
        grade = int(posted_grade)
    else:
        grade = panel_grade(request, question=question)
    ensure_grade_curriculum(3)
    ensure_grade_curriculum(4)
    exam_id = request.GET.get("exam") or request.POST.get("exam_id") or ""
    exam = None
    if str(exam_id).isdigit():
        exam = PrintExam.objects.filter(pk=int(exam_id)).first()

    subjects = list(ilkokul_subjects(3).prefetch_related("topics")) + list(
        ilkokul_subjects(4).prefetch_related("topics")
    )
    selected_subject_id = question.topic.subject_id if question else None
    selected_topic_id = question.topic_id if question else None
    draft = question
    if request.method == "POST":
        raw_subject = request.POST.get("subject_id") or ""
        raw_topic = request.POST.get("topic_id") or ""
        if str(raw_subject).isdigit():
            selected_subject_id = int(raw_subject)
        if str(raw_topic).isdigit():
            selected_topic_id = int(raw_topic)
        subject_ok = bool(
            selected_subject_id
            and Subject.objects.filter(
                pk=selected_subject_id,
                is_active=True,
                content_bank=bank_for_grade(grade),
            ).exists()
        )
        topic = _topic_for_subject_choice(
            selected_subject_id or 0, selected_topic_id or 0
        )
        stem = (request.POST.get("stem") or "").strip()
        stem_below = (request.POST.get("stem_below") or "").strip()
        if not subject_ok:
            messages.error(request, "İlkokul dersi seçin.")
        elif topic is None:
            messages.error(request, "Müfredat konusu seçin.")
        elif question and (moved := subject_move_block([question], topic.subject_id)):
            messages.error(request, moved)
        elif not stem and not stem_below:
            messages.error(request, "Soru metni gerekli.")
        elif request.FILES.get("image") and _raster_image_error(request.FILES.get("image")):
            messages.error(request, _raster_image_error(request.FILES.get("image")))
        elif request.FILES.get("image_2") and _raster_image_error(request.FILES.get("image_2")):
            messages.error(request, _raster_image_error(request.FILES.get("image_2")))
        elif request.FILES.get("solution_image") and _raster_image_error(
            request.FILES.get("solution_image")
        ):
            messages.error(
                request, _raster_image_error(request.FILES.get("solution_image"))
            )
        else:
            obj = question or Question(public_id=f"ilk_{uuid.uuid4().hex[:10]}")
            _apply_question_post(request, obj, topic)
            if not obj.option_a and not obj.option_a_image:
                messages.error(request, "A şıkkı gerekli.")
            else:
                if (
                    question
                    and obj.submission_source
                    in {
                        Question.SUBMISSION_SOURCE_TELEGRAM,
                        Question.SUBMISSION_SOURCE_PDF,
                    }
                    and not obj.panel_checked_at
                ):
                    obj.panel_checked_at = timezone.now()
                obj.save()
                exam_grade_n = 3 if exam and int(exam.grade or 4) == 3 else 4
                if exam and exam_grade_n != grade:
                    messages.error(request, "Soru ile deneme aynı sınıfta olmalı.")
                    return redirect("panel_print_exam_question_edit", question_id=obj.pk)
                if exam and not PrintExamItem.objects.filter(exam=exam, question=obj).exists():
                    from .week_lock import lock_message, question_allowed

                    if order_locked(exam):
                        messages.error(request, "Soru kaydedildi. " + ORDER_LOCK_MESSAGE)
                        return redirect("panel_print_exam_question_edit", question_id=obj.pk)
                    if not question_allowed(exam, obj):
                        messages.error(request, "Soru kaydedildi. " + lock_message(exam, 1))
                        return redirect("panel_print_exam_question_edit", question_id=obj.pk)
                    if not subject_is_included(exam, obj.topic.subject.slug):
                        messages.error(
                            request,
                            "Bu ders denemede seçili değil; soru kitapçığa eklenmedi.",
                        )
                        return redirect("panel_print_exam_question_edit", question_id=obj.pk)
                    ids = list(
                        PrintExamItem.objects.filter(exam=exam)
                        .order_by("number")
                        .values_list("question__public_id", flat=True)
                    )
                    ids.append(obj.public_id)
                    replace_questions_preserving_key(
                        exam,
                        normalize_subject_order(ids, subject_order_for_exam(exam)),
                    )
                    messages.success(request, "Soru kaydedildi ve kitapçığa eklendi.")
                    return redirect("panel_print_exam_edit", exam_id=exam.pk)
                if obj.is_published:
                    messages.success(request, "Soru kaydedildi.")
                else:
                    messages.warning(
                        request,
                        "Soru kaydedildi. Bu Soru Kullanılabilir işaretli olmadığı için deneme ve kitapçık havuzunda görünmez.",
                    )
                return redirect("panel_print_exam_question_edit", question_id=obj.pk)
        from .question_draft import keep_draft

        draft = keep_draft(request, question, topic, _apply_question_post)
        if request.FILES:
            messages.warning(request, "Yazdıklarınız korundu; seçtiğiniz görselleri yeniden ekleyin.")

    topics = []
    subtopics_by_topic: dict[str, list[str]] = {}
    for s in subjects:
        for t in s.topics.all():
            if t.is_active:
                topics.append(t)
                subs = subtopics_for_topic_slug(t.slug)
                if subs:
                    subtopics_by_topic[str(t.id)] = subs
    exam_choices = []
    added_by_exam: dict[int, object] = {}
    if question is not None:
        added_by_exam = {
            item.exam_id: item.added_at
            for item in PrintExamItem.objects.filter(question=question)
        }
        exam_qs = PrintExam.objects.annotate(item_n=Count("items")).order_by("-id")
        if grade == 3:
            exam_qs = exam_qs.filter(grade=3)
        else:
            exam_qs = exam_qs.exclude(grade=3)
        exam_choices = list(exam_qs[:80])
        for row in exam_choices:
            row.already_in = row.id in added_by_exam
            row.added_at = added_by_exam.get(row.id)
    from content.option_table_detect import extract_optcols_marker, strip_optcols_marker

    stem_clean = strip_optcols_marker(draft.stem) if draft else ""
    hdrs = extract_optcols_marker(draft.stem) if draft else []
    table_headers = [
        hdrs[0] if len(hdrs) > 0 else "",
        hdrs[1] if len(hdrs) > 1 else "",
        hdrs[2] if len(hdrs) > 2 else "",
    ]
    option_image_rows = []
    for letter in "ABCD":
        image = getattr(question, f"option_{letter.lower()}_image", None) if question else None
        option_image_rows.append(
            {
                "letter": letter,
                "field": f"option_{letter.lower()}_image",
                "url": image.url if image else "",
            }
        )
    return render(
        request,
        "panel/print_exam_question_form.html",
        {
            "page_title": (
                "Soru düzenle"
                if question
                else ("Yeni 3. sınıf sorusu" if grade == 3 else "Yeni ilkokul sorusu")
            ),
            "ilkokul_grade": grade,
            "sinif_qs": _sinif_qs(grade),
            "question": question,
            "draft": draft,
            "stem_clean": stem_clean,
            "figure_uri": figure_preview_uri(question),
            "skill_checked": skill_tag_checked(request, question),
            "table_headers": table_headers,
            "option_image_rows": option_image_rows,
            "subjects": subjects,
            "topics": topics,
            "subtopics_by_topic": subtopics_by_topic,
            "selected_subtopic": (draft.subtopic or "") if draft else "",
            "exam": exam,
            "exam_choices": exam_choices,
            "selected_subject_id": selected_subject_id,
            "selected_topic_id": selected_topic_id,
            "gemini_ok": gemini_configured(),
            "max_questions": MAX_QUESTIONS,
            "telegram_scan_image": bool(
                question
                and question.submission_source == Question.SUBMISSION_SOURCE_TELEGRAM
                and question.image
            ),
        },
    )


@login_required
@staff_required
@require_POST
def panel_print_exam_question_add_to_exam(
    request: HttpRequest, question_id: int
) -> HttpResponse:
    question = get_object_or_404(
        Question.objects.select_related("topic", "topic__subject"),
        pk=question_id,
        topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
    )
    exam_id = request.POST.get("exam_id") or ""
    exam = (
        PrintExam.objects.filter(pk=int(exam_id)).first()
        if str(exam_id).isdigit()
        else None
    )
    if exam is None:
        messages.error(request, "Kayıtlı bir deneme seçin.")
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    q_grade = grade_for_bank(question.topic.subject.content_bank)
    exam_grade_n = 3 if int(exam.grade or 4) == 3 else 4
    if q_grade != exam_grade_n:
        messages.error(request, "Soru ile deneme aynı sınıfta olmalı.")
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    if not question.is_published:
        messages.error(request, "Yayınlı olmayan soru kitapçığa eklenmez.")
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    if PrintExamItem.objects.filter(exam=exam, question=question).exists():
        messages.success(request, f"Bu soru zaten «{exam.title}» kitapçığında.")
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    if order_locked(exam):
        messages.error(request, ORDER_LOCK_MESSAGE)
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    if exam.items.count() >= MAX_QUESTIONS:
        messages.error(request, f"«{exam.title}» en fazla {MAX_QUESTIONS} soru alır.")
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    if not subject_is_included(exam, question.topic.subject.slug):
        messages.error(request, "Bu ders denemede seçili değil; soru kitapçığa eklenmedi.")
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    from .week_lock import lock_message, question_allowed

    if not question_allowed(exam, question):
        messages.error(request, lock_message(exam, 1))
        return redirect("panel_print_exam_question_edit", question_id=question.pk)
    ids = list(
        PrintExamItem.objects.filter(exam=exam)
        .order_by("number")
        .values_list("question__public_id", flat=True)
    )
    ids.append(question.public_id)
    replace_questions_preserving_key(
        exam, normalize_subject_order(ids, subject_order_for_exam(exam))
    )
    messages.success(request, f"Soru «{exam.title}» kitapçığına eklendi.")
    return redirect("panel_print_exam_question_edit", question_id=question.pk)


@login_required
@staff_required
@xframe_options_sameorigin
def panel_print_exam_question_print(
    request: HttpRequest, question_id: int
) -> HttpResponse:
    question = get_object_or_404(
        Question.objects.select_related("topic", "topic__subject", "scenario"),
        pk=question_id,
        topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
    )
    scenario_stem = ""
    if question.scenario_id and question.scenario:
        scenario_stem = question.scenario.stem or ""
    return render(
        request,
        "panel/print_exam_question_print.html",
        {
            "row": question_print_row(question, scenario_stem=scenario_stem),
            "question": question,
        },
    )


def _draft_question_print_row() -> dict:
    """Kaydedilmemiş yeni soru için boş kitapçık satırı."""
    return {
        "number": 1,
        "display_number": 1,
        "question": None,
        "subject": "",
        "subject_slug": "",
        "topic": "",
        "scenario_stem": "",
        "stem_above": "",
        "stem_below": "",
        "options": [
            {"letter": letter, "text": "", "image": None} for letter in OPTIONS
        ],
        "is_visual": False,
        "option_layout": "stack",
        "compact_options": False,
        "table_mode": "none",
        "figure_svg": "",
        "has_image": False,
        "has_image_2": False,
        "has_any_image": False,
        "image_box": None,
        "image_2_box": None,
        "map_uri": "",
    }


@login_required
@staff_required
@xframe_options_sameorigin
def panel_print_exam_question_print_draft(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "panel/print_exam_question_print.html",
        {
            "row": _draft_question_print_row(),
            "question": None,
        },
    )


@login_required
@staff_required
def panel_print_exam_question_preview(
    request: HttpRequest, question_id: int
) -> JsonResponse:
    question = get_object_or_404(
        Question.objects.filter(
            is_published=True,
            topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
        ),
        pk=question_id,
    )
    options = []
    for letter in "ABCD":
        options.append(
            {
                "letter": letter,
                "text": getattr(question, f"option_{letter.lower()}") or "",
            }
        )
    image = ""
    if question.image:
        image = question.image.url
    return JsonResponse(
        {
            "ok": True,
            "id": question.public_id,
            "stem": question.stem or "",
            "image": image,
            "options": options,
        }
    )


@login_required
@staff_required
@require_POST
def panel_print_exam_question_image(
    request: HttpRequest, question_id: int
) -> JsonResponse:
    question = get_object_or_404(
        Question,
        pk=question_id,
        topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
    )
    field = (request.POST.get("field") or "image").strip()
    allowed = {
        "image",
        "image_2",
        "solution_image",
        "option_a_image",
        "option_b_image",
        "option_c_image",
        "option_d_image",
    }
    if field not in allowed:
        return JsonResponse({"ok": False, "error": "Görsel alanı geçersiz."}, status=400)
    action = (request.POST.get("action") or "").strip()
    if request.POST.get("clear") == "1" or action == "delete":
        _clear_question_file(question, field)
        if field in {"image", "image_2"}:
            set_question_image_box(question, field, reset=True)
        return JsonResponse({"ok": True, "url": "", "deleted": True})
    if action == "layout":
        if field not in {"image", "image_2"}:
            return JsonResponse({"ok": False, "error": "Bu alan taşınamaz."}, status=400)
        box = set_question_image_box(
            question,
            field,
            w_mm=request.POST.get("w_mm"),
            x_mm=request.POST.get("x_mm"),
            y_mm=request.POST.get("y_mm"),
            reset=request.POST.get("reset") == "1",
        )
        return JsonResponse({"ok": True, "box": box})
    if action == "side":
        if field not in {"image", "image_2"}:
            return JsonResponse({"ok": False, "error": "Bu alan taşınamaz."}, status=400)
        side = set_question_image_side(question, request.POST.get("side") or "")
        return JsonResponse({"ok": True, "side": side})
    if action == "whiten":
        stored = getattr(question, field)
        if not stored or not stored.name:
            return JsonResponse({"ok": False, "error": "Önce bir görsel ekleyin."}, status=400)
        try:
            whiten_field_file_300dpi(stored)
        except Exception:
            return JsonResponse({"ok": False, "error": "Zemin beyazlatılamadı."}, status=400)
        question.save(update_fields=[field])
        stored = getattr(question, field)
        return JsonResponse({"ok": True, "url": stored.url if stored else ""})
    upload = request.FILES.get("image")
    err = _raster_image_error(upload)
    if err:
        return JsonResponse({"ok": False, "error": err}, status=400)
    _replace_question_file(
        question, field, upload, process_300dpi=(action != "restore")
    )
    stored = getattr(question, field)
    return JsonResponse({"ok": True, "url": stored.url if stored else ""})


@login_required
@staff_required
@require_POST
def panel_print_exam_question_delete(request: HttpRequest, question_id: int) -> HttpResponse:
    question = get_object_or_404(
        Question,
        pk=question_id,
        topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
    )
    grade = grade_for_bank(question.topic.subject.content_bank)
    blocked = usage_block_message([question])
    if blocked:
        messages.error(request, blocked)
        return _pool_redirect(grade=grade)
    question.delete()
    messages.success(request, "Soru silindi.")
    return _pool_redirect(grade=grade)


@login_required
@staff_required
@require_POST
def panel_print_exam_topic_new(request: HttpRequest) -> HttpResponse:
    subject = get_object_or_404(
        Subject,
        pk=request.POST.get("subject_id"),
        content_bank__in=Subject.ILKOKUL_BANKS,
    )
    ensure_grade_curriculum(grade_for_bank(subject.content_bank))
    name = (request.POST.get("name") or "").strip()[:160]
    if not name:
        messages.error(request, "Konu adı gerekli.")
        return _pool_redirect(subject.pk, "konu", grade_for_bank(subject.content_bank))
    prefix = "ilk3-ozel" if subject.content_bank == Subject.BANK_ILKOKUL3 else "ilk-ozel"
    slug = f"{prefix}-{uuid.uuid4().hex[:8]}"
    Topic.objects.create(
        subject=subject,
        slug=slug,
        name=name,
        sort_order=subject.topics.count() + 1,
        is_active=True,
    )
    messages.success(request, f"«{name}» konusu eklendi.")
    return _pool_redirect(subject.pk, "konu", grade_for_bank(subject.content_bank))


def _ilkokul_topic_row(topic_id: int) -> Topic:
    return get_object_or_404(
        Topic.objects.select_related("subject"),
        pk=topic_id,
        subject__content_bank__in=Subject.ILKOKUL_BANKS,
    )


@login_required
@staff_required
@require_POST
def panel_print_exam_topic_edit(request: HttpRequest, topic_id: int) -> HttpResponse:
    topic = _ilkokul_topic_row(topic_id)
    name = (request.POST.get("name") or "").strip()[:160]
    subject = Subject.objects.filter(
        pk=request.POST.get("subject_id"),
        content_bank=topic.subject.content_bank,
    ).first()
    if not name or subject is None:
        messages.error(request, "Konu adı ve ilkokul dersi gerekli.")
        return _pool_redirect(
            topic.subject_id, "konu", grade_for_bank(topic.subject.content_bank)
        )
    moved = subject_move_block(topic.questions.all(), subject.pk)
    if moved:
        messages.error(request, moved)
        return _pool_redirect(topic.subject_id, "konu", grade_for_bank(topic.subject.content_bank))
    topic.name = name
    topic.subject = subject
    topic.is_active = True
    topic.save(update_fields=["name", "subject", "is_active"])
    messages.success(request, f"«{name}» güncellendi.")
    return _pool_redirect(subject.pk, "konu", grade_for_bank(subject.content_bank))


@login_required
@staff_required
@require_POST
def panel_print_exam_topic_delete(request: HttpRequest, topic_id: int) -> HttpResponse:
    topic = _ilkokul_topic_row(topic_id)
    name = topic.name
    subject_id = topic.subject_id
    n = topic.questions.count()
    blocked = usage_block_message(topic.questions.all())
    if blocked:
        messages.error(request, blocked)
        return _pool_redirect(subject_id, "konu", grade_for_bank(topic.subject.content_bank))
    topic.questions.all().delete()
    if topic.slug in ilkokul_seed_topic_slugs():
        topic.is_active = False
        topic.save(update_fields=["is_active"])
    else:
        topic.delete()
    if n:
        messages.success(request, f"«{name}» ve {n} soru silindi.")
    else:
        messages.success(request, f"«{name}» silindi.")
    return _pool_redirect(
        subject_id, "konu", grade_for_bank(topic.subject.content_bank)
    )
