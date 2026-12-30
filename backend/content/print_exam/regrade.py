"""Okunmuş karneleri güncel cevap anahtarıyla yeniden puanlar."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from content.models import PrintExam

from .assemble import booklet_public_ids
from .exam_guard import missing_answers, missing_answers_message
from .grading import grade_print_exam

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _same_order(report: dict, current: list[str]) -> bool:
    """Cevaplar sıraya göre saklanır; sıra değiştiyse yeniden puanlamak yanlış olur."""
    rows = (report or {}).get("questions") or []
    if not rows or not all(row.get("public_id") for row in rows):
        return False
    return [row["public_id"] for row in rows] == current


@transaction.atomic
def regrade_exam(exam: PrintExam) -> tuple[int, int, int]:
    """(puanlanan, sonucu değişen, atlanan)."""
    orders = {kind: booklet_public_ids(exam, kind) for kind in ("A", "B")}
    done = changed = skipped = 0
    for scan in exam.scans.select_for_update():
        kind = "B" if scan.booklet_kind == "B" else "A"
        old = scan.topic_report or {}
        if not _same_order(old, orders[kind]):
            skipped += 1
            continue
        new = grade_print_exam(exam, scan.answers or {}, booklet_kind=kind)
        if [r.get("outcome") for r in old["questions"]] != [r["outcome"] for r in new["questions"]]:
            changed += 1
        scan.topic_report = new
        scan.save(update_fields=["topic_report"])
        done += 1
    return done, changed, skipped


@login_required
@staff_required
@require_POST
def panel_print_exam_regrade(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    back = redirect(reverse("panel_print_exam_edit", kwargs={"exam_id": exam.pk}))
    missing = missing_answers(exam)
    if missing:
        messages.error(request, "Yeniden puanlanmadı. " + missing_answers_message(missing))
        return back
    done, changed, skipped = regrade_exam(exam)
    if done:
        messages.success(request, f"{done} karne yeniden puanlandı; {changed} karnenin sonucu değişti.")
    if skipped:
        messages.error(
            request,
            f"{skipped} karne atlandı: okunduktan sonra soru sırası veya seçimi değişmiş. "
            "Bu formları yeniden okutun.",
        )
    if not done and not skipped:
        messages.error(request, "Yeniden puanlanacak karne yok.")
    return back
