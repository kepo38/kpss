"""Panel — PDF kırma, cevap anahtarı, toplu optik okuma."""

from __future__ import annotations

from collections import Counter

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from content.models import PrintExam, Topic
from content.ocr_gemini import gemini_configured

from .answer_key import apply_answer_key
from .bank import bank_for_grade, ensure_grade_curriculum, panel_grade
from .exam_guard import ORDER_LOCK_MESSAGE, missing_answers, missing_answers_message, order_locked
from .key_parser import AnswerKeyError
from .key_upload import key_from_bytes, key_from_text
from .pdf_ingest import ingest_upload
from .pdf_pages import MAX_INLINE_PDF
from .scan_admin import bulk_error_messages
from .scan_ingest import bulk_scan_uploads

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _read_upload(upload, limit: int = MAX_INLINE_PDF) -> bytes:
    data = upload.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Dosya en fazla 12 MB olabilir.")
    return data


@login_required
@staff_required
@require_POST
def panel_print_exam_pdf_ingest(request: HttpRequest) -> HttpResponse:
    exam_id = request.POST.get("exam_id") or ""
    exam = PrintExam.objects.filter(pk=int(exam_id)).first() if str(exam_id).isdigit() else None
    grade = panel_grade(request, exam=exam)
    ensure_grade_curriculum(grade)
    if exam:
        back = redirect("panel_print_exam_edit", exam_id=exam.pk)
    else:
        from django.urls import reverse

        url = reverse("panel_print_exam_questions")
        back = redirect(f"{url}?sinif=3" if grade == 3 else url)
    if order_locked(exam):
        messages.error(request, ORDER_LOCK_MESSAGE)
        return back
    upload = request.FILES.get("booklet")
    if not upload:
        messages.error(request, "PDF veya sayfa fotoğrafı seçin.")
        return back
    topic = None
    raw_topic = request.POST.get("topic_id") or ""
    if str(raw_topic).isdigit():
        topic = Topic.objects.filter(
            pk=int(raw_topic),
            is_active=True,
            subject__content_bank=bank_for_grade(grade),
        ).first()
    if not gemini_configured():
        messages.error(request, "GEMINI_API_KEY yok — PDF kırma çalışmaz.")
        return back
    try:
        data = _read_upload(upload)
        created = ingest_upload(
            data,
            getattr(upload, "name", "") or "kitap.pdf",
            default_topic=topic,
            exam=exam,
            grade=grade,
        )
    except Exception as exc:
        messages.error(request, str(exc)[:280])
        return back
    warnings = getattr(created, "warnings", [])
    for warning in warnings:
        messages.warning(request, warning)
    if not created:
        if not warnings:
            messages.error(request, "Dosyada soru bulunamadı.")
        return back
    extra = " ve kitapçığa eklendi" if exam else ""
    if exam:
        from .week_lock import filter_questions, lock_message

        locked = len(created) - len(filter_questions(exam, created))
        added = exam.items.filter(question__in=[q.pk for q in created]).count()
        if added < len(created):
            extra = f", {added} tanesi kitapçığa eklendi"
        if locked:
            messages.error(request, lock_message(exam, locked))
    parts = ", ".join(
        f"{name} {n}"
        for name, n in Counter(q.topic.subject.name for q in created).items()
    )
    scan = f" ({parts})" if parts else ""
    messages.success(
        request,
        f"{len(created)} soru kırıldı{scan}{extra}. Ders tarandı, çözüm yazıldı; kontrol edip gerekirse düzeltin.",
    )
    return back


@login_required
@staff_required
@require_POST
def panel_print_exam_answer_key(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    key: dict[str, str] = {}
    upload = request.FILES.get("key_file")
    if upload:
        try:
            data = _read_upload(upload)
            key = key_from_bytes(data, getattr(upload, "name", "") or "", exam)
        except Exception as exc:
            messages.error(request, f"Anahtar dosyası okunamadı: {str(exc)[:200]}")
            return redirect("panel_print_exam_edit", exam_id=exam.pk)
        if not key:
            messages.error(request, "Anahtar dosyasında cevap bulunamadı; anahtar değişmedi.")
            return redirect("panel_print_exam_edit", exam_id=exam.pk)
    else:
        try:
            key = key_from_text(request.POST.get("answer_key_text") or "", exam)
        except AnswerKeyError as exc:
            messages.error(request, f"Anahtar kaydedilmedi. {exc}")
            return redirect("panel_print_exam_edit", exam_id=exam.pk)
    if not key:
        messages.error(
            request,
            "Cevap anahtarı boş. ABCD… veya 1-A 2-B yazın, ya da doldurulmuş optik formu yükleyin.",
        )
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    # Kısmi anahtar diğer soruların kayıtlı cevabını silmez.
    apply_answer_key(exam, {**(exam.answer_key or {}), **key})
    messages.success(
        request,
        f"Cevap anahtarı kaydedildi ({len(key)} soru). Toplu okuma bunu kullanır; soru çözülmez.",
    )
    return redirect("panel_print_exam_edit", exam_id=exam.pk)


@login_required
@staff_required
@require_POST
def panel_print_exam_bulk_scan(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    if exam.question_count < 1:
        messages.error(request, "Önce kitapçığa soru ekleyin.")
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    if not (exam.answer_key or {}):
        messages.error(request, "Önce cevap anahtarını yükleyin veya yazın.")
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    missing = missing_answers(exam)
    if missing:
        messages.error(request, missing_answers_message(missing))
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    files = request.FILES.getlist("form_photos")
    if not files:
        messages.error(request, "En az bir optik form fotoğrafı seçin.")
        return redirect("panel_print_exam_edit", exam_id=exam.pk)
    ok, errors = bulk_scan_uploads(exam, files, (request.POST.get("booklet_kind") or "").upper())
    if ok:
        messages.success(request, f"{ok} form okundu.")
    for err in bulk_error_messages(errors):
        messages.error(request, err)
    return redirect("panel_print_exam_edit", exam_id=exam.pk)
