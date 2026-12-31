"""Deneme formundaki soru seçim listesini parça parça yükler ve tüm derste arar."""

from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET

from content.models import PrintExam

from .week_lock import filter_questions

PICK_PAGE = 80


def pick_topics(rows: list) -> list[dict]:
    """Dersteki yayınlı soruların konuları, ilk geçiş sırasıyla."""
    seen = {}
    for q in rows:
        topic = q.topic
        if topic.slug not in seen:
            seen[topic.slug] = {"slug": topic.slug, "name": topic.name}
    return list(seen.values())


def first_page(rows: list, chosen: list, usage_for) -> tuple[list, dict]:
    """İlk parça + dışarıda kalan seçili sorular. Sıra, sonraki parçalarla aynıdır."""
    head, rest = rows[:PICK_PAGE], rows[PICK_PAGE:]
    if not rest:
        return head, {}
    kept = {q.public_id for q in chosen}
    extra = [q for q in rest if q.public_id in kept]
    later = [q for q in rest if q.public_id not in kept]
    if not later:
        return head + extra, {}
    usage = usage_for([q.id for q in later])
    return head + extra, {
        "more_count": len(later),
        "more_offset": PICK_PAGE,
        # Henüz yüklenmeyen sorular da havuz sayısına katılsın.
        "more_usage": json.dumps({q.public_id: usage.get(q.id, "") for q in later}),
    }


def _fold(text: str) -> str:
    return (text or "").replace("İ", "i").replace("I", "ı").lower()


@login_required
@user_passes_test(lambda u: u.is_active and u.is_staff)
@require_GET
def panel_print_exam_pick_more(request):
    from .assemble import _published_for_slug, _slugs_for, _usage_exam_ids, exam_grade

    raw_exam = request.GET.get("exam") or ""
    if raw_exam.isdigit():
        exam = get_object_or_404(PrintExam, pk=int(raw_exam))
    else:
        exam = PrintExam(grade=3 if request.GET.get("sinif") == "3" else 4)
    slug = request.GET.get("ders") or ""
    if slug not in _slugs_for(exam_grade(exam)):
        return JsonResponse({"ok": False}, status=400)
    rows = filter_questions(exam, _published_for_slug(slug))
    konu = (request.GET.get("konu") or "").strip()
    if konu:
        rows = [q for q in rows if q.topic.slug == konu]
    words = _fold(request.GET.get("q") or "").split()[:8]
    if words:
        def hit(q):
            hay = _fold(" ".join((q.topic.name, q.subtopic or "", q.stem or "", q.stem_below or "", q.public_id)))
            return all(w in hay for w in words)

        rows = [q for q in rows if hit(q)]
    raw_offset = request.GET.get("offset") or ""
    start = int(raw_offset) if raw_offset.isdigit() else 0
    chunk = rows[start : start + PICK_PAGE]
    usage = _usage_exam_ids([q.id for q in chunk], exam.pk)
    for q in chunk:
        q.used_exam_ids = usage.get(q.id, "")
    html = render_to_string(
        "panel/partials/print_exam_pick_rows.html",
        {"card": {"slug": slug, "questions": chunk, "included": True}},
    )
    end = start + PICK_PAGE
    return JsonResponse({
        "ok": True, "html": html, "total": len(rows), "next": end if end < len(rows) else None,
    })
