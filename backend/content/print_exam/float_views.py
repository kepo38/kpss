"""Panel — kitapçık serbest görsel yükle / taşı / sil."""

from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from content.models import PrintExam, PrintExamFloatImage

from .float_images import (
    clamp_box,
    default_box,
    normalize_kind,
    serialize_float,
    valid_page_key,
    validate_upload,
)
from .print_dpi import prepare_question_image_300dpi

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _json_body(request: HttpRequest) -> dict:
    if request.content_type and "application/json" in request.content_type:
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}
    return {}


@login_required
@staff_required
@require_POST
def panel_print_exam_float_upload(request: HttpRequest, exam_id: int) -> JsonResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    page_key = valid_page_key(request.POST.get("page_key") or "")
    if not page_key:
        return JsonResponse({"ok": False, "error": "Sayfa seçilmedi."}, status=400)
    upload = request.FILES.get("image")
    err = validate_upload(upload)
    if err:
        return JsonResponse({"ok": False, "error": err}, status=400)
    kind = normalize_kind(request.POST.get("booklet_kind") or "A")
    x, y, w, h = default_box(upload)
    if request.POST.get("x_mm"):
        x, y, w, h = clamp_box(
            request.POST.get("x_mm"),
            request.POST.get("y_mm"),
            request.POST.get("w_mm") or w,
            request.POST.get("h_mm") or h,
        )
    row = PrintExamFloatImage.objects.create(
        exam=exam,
        booklet_kind=kind,
        page_key=page_key,
        image=prepare_question_image_300dpi(upload),
        x_mm=x,
        y_mm=y,
        w_mm=w,
        h_mm=h,
    )
    return JsonResponse({"ok": True, "image": serialize_float(row)})


@login_required
@staff_required
@require_POST
def panel_print_exam_float_update(
    request: HttpRequest, exam_id: int, image_id: int
) -> JsonResponse:
    row = get_object_or_404(PrintExamFloatImage, pk=image_id, exam_id=exam_id)
    data = _json_body(request) or request.POST
    x, y, w, h = clamp_box(
        data.get("x_mm", row.x_mm),
        data.get("y_mm", row.y_mm),
        data.get("w_mm", row.w_mm),
        data.get("h_mm", row.h_mm),
    )
    row.x_mm, row.y_mm, row.w_mm, row.h_mm = x, y, w, h
    row.save(update_fields=["x_mm", "y_mm", "w_mm", "h_mm"])
    return JsonResponse({"ok": True, "image": serialize_float(row)})


@login_required
@staff_required
@require_POST
def panel_print_exam_float_replace(
    request: HttpRequest, exam_id: int, image_id: int
) -> JsonResponse:
    row = get_object_or_404(PrintExamFloatImage, pk=image_id, exam_id=exam_id)
    upload = request.FILES.get("image")
    err = validate_upload(upload)
    if err:
        return JsonResponse({"ok": False, "error": err}, status=400)
    old_name = row.image.name if row.image else ""
    row.image = prepare_question_image_300dpi(upload)
    update_fields = ["image"]
    if request.POST.get("w_mm") or request.POST.get("h_mm"):
        x, y, w, h = clamp_box(
            request.POST.get("x_mm") or row.x_mm,
            request.POST.get("y_mm") or row.y_mm,
            request.POST.get("w_mm") or row.w_mm,
            request.POST.get("h_mm") or row.h_mm,
        )
        row.x_mm, row.y_mm, row.w_mm, row.h_mm = x, y, w, h
        update_fields.extend(["x_mm", "y_mm", "w_mm", "h_mm"])
    row.save(update_fields=update_fields)
    if old_name and old_name != row.image.name:
        row.image.storage.delete(old_name)
    return JsonResponse({"ok": True, "image": serialize_float(row)})


@login_required
@staff_required
@require_POST
def panel_print_exam_float_hide(request: HttpRequest, exam_id: int) -> JsonResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    data = _json_body(request) or request.POST
    key = str(data.get("key") or "").strip()[:180]
    if not key:
        return JsonResponse({"ok": False, "error": "Görsel anahtarı gerekli."}, status=400)
    stored = exam.print_options if isinstance(exam.print_options, dict) else {}
    hidden = stored.get("hidden_images")
    if not isinstance(hidden, list):
        hidden = []
    show = data.get("show") in (True, "1", "true", "True")
    if show:
        hidden = [item for item in hidden if item != key]
    elif key not in hidden:
        hidden.append(key)
    stored["hidden_images"] = hidden[-80:]
    exam.print_options = stored
    exam.save(update_fields=["print_options", "updated_at"])
    return JsonResponse({"ok": True, "hidden_images": stored["hidden_images"]})


@login_required
@staff_required
@require_POST
def panel_print_exam_float_delete(
    request: HttpRequest, exam_id: int, image_id: int
) -> JsonResponse:
    row = get_object_or_404(PrintExamFloatImage, pk=image_id, exam_id=exam_id)
    row.delete()
    return JsonResponse({"ok": True})
