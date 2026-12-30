"""İlkokul sorusundaki otomatik çizimi (SVG şekil) kaldırma."""

from __future__ import annotations

import base64

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from content.models import Question, Subject
from content.svg_sanitize import sanitize_figure_svg

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def figure_preview_uri(question) -> str:
    """Soru formunda gösterilecek çizim; <img> içinde kalır, sayfa stiline karışmaz."""
    raw = (getattr(question, "figure_svg", "") or "").strip()
    svg = sanitize_figure_svg(raw) if raw else ""
    if not svg:
        return ""
    if "xmlns=" not in svg:
        svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


@login_required
@staff_required
@require_POST
def panel_print_exam_figure_delete(request: HttpRequest, question_id: int) -> JsonResponse:
    question = get_object_or_404(
        Question,
        pk=question_id,
        topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
    )
    question.figure_svg = ""
    question.save(update_fields=["figure_svg", "updated_at"])
    return JsonResponse({"ok": True, "deleted": True})
