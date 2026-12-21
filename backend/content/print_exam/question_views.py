"""İlkokul soru havuzu — KPSS manuel/OCR ekranından ayrı."""

from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Count
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from content.models import PrintExam, PrintExamItem, Question, Subject, Topic

from content.ocr_gemini import gemini_configured

from .bank import (
    ensure_ilkokul_curriculum,
    ilkokul_questions,
    ilkokul_seed_topic_slugs,
    ilkokul_subjects,
)
from .booklet import replace_exam_questions
from .float_images import validate_upload

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _pool_redirect(subject_id: int | None = None) -> HttpResponse:
    url = reverse("panel_print_exam_questions")
    if subject_id:
        return redirect(f"{url}?subject={subject_id}")
    return redirect(url)


def _ilkokul_topic(topic_id: int) -> Topic | None:
    return (
        Topic.objects.filter(
            pk=topic_id,
            is_active=True,
            subject__content_bank=Subject.BANK_ILKOKUL,
        )
        .select_related("subject")
        .first()
    )


def _topic_for_subject(subject_id: int) -> Topic | None:
    """Soru forma ders seçilir; ilk aktif konu (yoksa Genel) kullanılır."""
    subject = Subject.objects.filter(
        pk=subject_id,
        is_active=True,
        content_bank=Subject.BANK_ILKOKUL,
    ).first()
    if subject is None:
        return None
    topic = (
        Topic.objects.filter(subject=subject, is_active=True)
        .order_by("sort_order", "id")
        .first()
    )
    if topic:
        return topic
    return Topic.objects.create(
        subject=subject,
        slug=f"ilk-genel-{uuid.uuid4().hex[:8]}",
        name="Genel",
        sort_order=0,
        is_active=True,
    )


def _raster_image_error(upload) -> str:
    err = validate_upload(upload)
    if err:
        return err
    name = (getattr(upload, "name", "") or "").lower()
    ctype = (getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
    if name.endswith(".svg") or ctype == "image/svg+xml":
        return "Soru görseli PNG veya JPG olmalı."
    return ""


def _replace_question_file(question: Question, field: str, upload) -> None:
    current = getattr(question, field)
    old_name = current.name if current else ""
    setattr(question, field, upload)
    question.save(update_fields=[field])
    stored = getattr(question, field)
    if old_name and stored and old_name != stored.name:
        stored.storage.delete(old_name)


def _apply_question_post(request: HttpRequest, question: Question, topic: Topic) -> None:
    question.topic = topic
    question.stem = (request.POST.get("stem") or "").strip()
    question.subtopic = (request.POST.get("subtopic") or "").strip()[:160]
    question.option_a = (request.POST.get("option_a") or "").strip()[:500]
    question.option_b = (request.POST.get("option_b") or "").strip()[:500]
    question.option_c = (request.POST.get("option_c") or "").strip()[:500]
    question.option_d = (request.POST.get("option_d") or "").strip()[:500]
    question.option_e = ""
    correct = (request.POST.get("correct_option") or "").strip().upper()
    question.correct_option = correct if correct in "ABCD" else ""
    question.solution = (request.POST.get("solution") or "").strip()
    question.is_published = request.POST.get("is_published") == "1"
    image = request.FILES.get("image")
    if image and not _raster_image_error(image):
        question.image = image
    sol_img = request.FILES.get("solution_image")
    if sol_img and not _raster_image_error(sol_img):
        question.solution_image = sol_img


@login_required
@staff_required
def panel_print_exam_questions(request: HttpRequest) -> HttpResponse:
    ensure_ilkokul_curriculum()
    qs = ilkokul_questions().order_by("-id")
    subject_id = request.GET.get("subject") or ""
    selected_subject_id = int(subject_id) if subject_id.isdigit() else None
    if selected_subject_id:
        qs = qs.filter(topic__subject_id=selected_subject_id)
    subjects = list(ilkokul_subjects())
    topics = []
    if selected_subject_id:
        topics = list(
            Topic.objects.filter(
                is_active=True,
                subject_id=selected_subject_id,
                subject__content_bank=Subject.BANK_ILKOKUL,
            )
            .annotate(question_n=Count("questions"))
            .order_by("sort_order", "name")
        )
    return render(
        request,
        "panel/print_exam_questions.html",
        {
            "page_title": "İlkokul soru havuzu",
            "questions": qs[:300],
            "subjects": subjects,
            "topics": topics,
            "selected_subject_id": selected_subject_id,
            "question_count": qs.count(),
            "gemini_ok": gemini_configured(),
        },
    )


@login_required
@staff_required
def panel_print_exam_question_edit(
    request: HttpRequest, question_id: int | None = None
) -> HttpResponse:
    ensure_ilkokul_curriculum()
    question = None
    if question_id:
        question = get_object_or_404(
            Question.objects.select_related("topic", "topic__subject"),
            pk=question_id,
            topic__subject__content_bank=Subject.BANK_ILKOKUL,
        )
    exam_id = request.GET.get("exam") or request.POST.get("exam_id") or ""
    exam = None
    if str(exam_id).isdigit():
        exam = PrintExam.objects.filter(pk=int(exam_id)).first()

    subjects = list(ilkokul_subjects().prefetch_related("topics"))
    selected_subject_id = question.topic.subject_id if question else None
    if request.method == "POST":
        raw_subject = request.POST.get("subject_id") or ""
        if str(raw_subject).isdigit():
            selected_subject_id = int(raw_subject)
        topic = _topic_for_subject(selected_subject_id or 0)
        stem = (request.POST.get("stem") or "").strip()
        if topic is None:
            messages.error(request, "İlkokul dersi seçin.")
        elif not stem:
            messages.error(request, "Soru metni gerekli.")
        elif request.FILES.get("image") and _raster_image_error(request.FILES.get("image")):
            messages.error(request, _raster_image_error(request.FILES.get("image")))
        elif request.FILES.get("solution_image") and _raster_image_error(
            request.FILES.get("solution_image")
        ):
            messages.error(
                request, _raster_image_error(request.FILES.get("solution_image"))
            )
        else:
            obj = question or Question(public_id=f"ilk_{uuid.uuid4().hex[:10]}")
            _apply_question_post(request, obj, topic)
            if not obj.option_a:
                messages.error(request, "A şıkkı gerekli.")
            else:
                obj.save()
                if exam and not PrintExamItem.objects.filter(exam=exam, question=obj).exists():
                    ids = list(
                        PrintExamItem.objects.filter(exam=exam)
                        .order_by("number")
                        .values_list("question__public_id", flat=True)
                    )
                    ids.append(obj.public_id)
                    replace_exam_questions(exam, ids)
                    messages.success(request, "Soru kaydedildi ve kitapçığa eklendi.")
                    return redirect("panel_print_exam_edit", exam_id=exam.pk)
                messages.success(request, "Soru kaydedildi.")
                return redirect("panel_print_exam_question_edit", question_id=obj.pk)

    topics = []
    for s in subjects:
        for t in s.topics.all():
            if t.is_active:
                topics.append(t)
    return render(
        request,
        "panel/print_exam_question_form.html",
        {
            "page_title": "Soru düzenle" if question else "Yeni ilkokul sorusu",
            "question": question,
            "subjects": subjects,
            "topics": topics,
            "exam": exam,
            "selected_subject_id": selected_subject_id,
            "gemini_ok": gemini_configured(),
        },
    )


@login_required
@staff_required
def panel_print_exam_question_preview(
    request: HttpRequest, question_id: int
) -> JsonResponse:
    question = get_object_or_404(
        ilkokul_questions().filter(is_published=True),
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
        topic__subject__content_bank=Subject.BANK_ILKOKUL,
    )
    field = (request.POST.get("field") or "image").strip()
    allowed = {
        "image",
        "solution_image",
        "option_a_image",
        "option_b_image",
        "option_c_image",
        "option_d_image",
    }
    if field not in allowed:
        return JsonResponse({"ok": False, "error": "Görsel alanı geçersiz."}, status=400)
    upload = request.FILES.get("image")
    err = _raster_image_error(upload)
    if err:
        return JsonResponse({"ok": False, "error": err}, status=400)
    _replace_question_file(question, field, upload)
    stored = getattr(question, field)
    return JsonResponse({"ok": True, "url": stored.url if stored else ""})


@login_required
@staff_required
@require_POST
def panel_print_exam_question_delete(request: HttpRequest, question_id: int) -> HttpResponse:
    question = get_object_or_404(
        Question,
        pk=question_id,
        topic__subject__content_bank=Subject.BANK_ILKOKUL,
    )
    question.delete()
    messages.success(request, "Soru silindi.")
    return redirect("panel_print_exam_questions")


@login_required
@staff_required
@require_POST
def panel_print_exam_topic_new(request: HttpRequest) -> HttpResponse:
    ensure_ilkokul_curriculum()
    subject = get_object_or_404(
        Subject, pk=request.POST.get("subject_id"), content_bank=Subject.BANK_ILKOKUL
    )
    name = (request.POST.get("name") or "").strip()[:160]
    if not name:
        messages.error(request, "Konu adı gerekli.")
        return _pool_redirect(subject.pk)
    slug = f"ilk-ozel-{uuid.uuid4().hex[:8]}"
    Topic.objects.create(
        subject=subject,
        slug=slug,
        name=name,
        sort_order=subject.topics.count() + 1,
        is_active=True,
    )
    messages.success(request, f"«{name}» konusu eklendi.")
    return _pool_redirect(subject.pk)


def _ilkokul_topic_row(topic_id: int) -> Topic:
    return get_object_or_404(
        Topic.objects.select_related("subject"),
        pk=topic_id,
        subject__content_bank=Subject.BANK_ILKOKUL,
    )


@login_required
@staff_required
@require_POST
def panel_print_exam_topic_edit(request: HttpRequest, topic_id: int) -> HttpResponse:
    topic = _ilkokul_topic_row(topic_id)
    name = (request.POST.get("name") or "").strip()[:160]
    subject = Subject.objects.filter(
        pk=request.POST.get("subject_id"),
        content_bank=Subject.BANK_ILKOKUL,
    ).first()
    if not name or subject is None:
        messages.error(request, "Konu adı ve ilkokul dersi gerekli.")
        return _pool_redirect(topic.subject_id)
    topic.name = name
    topic.subject = subject
    topic.is_active = True
    topic.save(update_fields=["name", "subject", "is_active"])
    messages.success(request, f"«{name}» güncellendi.")
    return _pool_redirect(subject.pk)


@login_required
@staff_required
@require_POST
def panel_print_exam_topic_delete(request: HttpRequest, topic_id: int) -> HttpResponse:
    topic = _ilkokul_topic_row(topic_id)
    name = topic.name
    subject_id = topic.subject_id
    n = topic.questions.count()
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
    return _pool_redirect(subject_id)
