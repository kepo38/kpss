"""Panel — kitapçıkta soru yeri ve kaydırma."""

from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from content.models import PrintExam

from .assemble import booklet_public_ids
from .layout import reorder_question, set_nudge
from .print_options import resolved_print_options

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
def panel_print_exam_question_layout(request: HttpRequest, exam_id: int) -> JsonResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    data = _json_body(request)
    options = resolved_print_options(exam)
    kind = str(data.get("booklet_kind") or "A").strip().upper()
    if not options.get("make_ab_booklets") or kind != "B":
        kind = "A"
    action = str(data.get("action") or "").strip()
    public_id = str(data.get("public_id") or "").strip()
    try:
        if action == "nudge":
            mm = set_nudge(exam, kind, public_id, data.get("dy_mm"))
            return JsonResponse({"ok": True, "dy_mm": mm, "reload": False})
        if action in {"swap", "move"}:
            delta = 0
            if action == "move":
                try:
                    delta = int(data.get("delta") or 0)
                except (TypeError, ValueError):
                    delta = 0
            reorder_question(
                exam,
                kind,
                public_id,
                target_id=str(data.get("target_id") or "").strip(),
                delta=delta,
            )
            return JsonResponse(
                {
                    "ok": True,
                    "reload": True,
                    "a_ids": booklet_public_ids(exam, "A"),
                }
            )
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    return JsonResponse({"ok": False, "error": "İşlem yok."}, status=400)
