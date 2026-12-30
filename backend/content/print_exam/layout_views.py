"""Panel — kitapçıkta soru yeri ve kaydırma."""

from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from content.models import PrintExam

from .assemble import booklet_public_ids
from .exam_guard import ensure_order_open
from .layout import (
    reorder_question,
    set_image_box,
    set_image_position,
    set_image_side,
    set_image_text,
    set_nudge,
)
from .pack import optimize_exam_order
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
        if action in {"auto_pack", "swap", "move", "place"}:
            ensure_order_open(exam)
        if action == "nudge":
            mm = set_nudge(exam, kind, public_id, data.get("dy_mm"))
            return JsonResponse({"ok": True, "dy_mm": mm, "reload": False})
        if action == "image_box":
            box = set_image_box(
                exam,
                kind,
                public_id,
                field=str(data.get("field") or "image"),
                w_mm=data.get("w_mm"),
                x_mm=data.get("x_mm"),
                y_mm=data.get("y_mm"),
                reset=bool(data.get("reset")),
            )
            return JsonResponse({"ok": True, "box": box, "reload": False})
        if action == "image_side":
            side = set_image_side(exam, public_id, str(data.get("side") or ""))
            return JsonResponse({"ok": True, "side": side, "reload": False})
        if action == "image_pos":
            pos = set_image_position(exam, public_id, str(data.get("position") or ""))
            return JsonResponse({"ok": True, "position": pos, "reload": False})
        if action == "image_text":
            saved = set_image_text(
                exam,
                public_id,
                str(data.get("stem") or ""),
                str(data.get("stem_below") or ""),
            )
            return JsonResponse({"ok": True, **saved, "reload": False})
        if action == "auto_pack":
            raw_heights = data.get("heights")
            heights: dict[str, float] | None = None
            if isinstance(raw_heights, dict):
                heights = {}
                for k, v in raw_heights.items():
                    try:
                        val = float(v)
                    except (TypeError, ValueError):
                        continue
                    if val > 0:
                        heights[str(k)] = val
            col_h = None
            gap_v = None
            try:
                if data.get("col_height") is not None:
                    col_h = float(data.get("col_height"))
                if data.get("gap") is not None:
                    gap_v = float(data.get("gap"))
            except (TypeError, ValueError):
                col_h = None
                gap_v = None
            new_ids, changed = optimize_exam_order(
                exam,
                kind,
                heights_by_id=heights,
                col_height=col_h,
                gap=gap_v,
            )
            return JsonResponse(
                {
                    "ok": True,
                    "changed": changed,
                    "reload": changed,
                    "ids": new_ids,
                    "a_ids": booklet_public_ids(exam, "A"),
                }
            )
        if action in {"swap", "move", "place"}:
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
                place=str(data.get("place") or "") if action == "place" else "",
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
