"""Yayındaki denemenin sırasını, kullanılan soruları ve eksik cevapları korur."""

from __future__ import annotations

from content.models import PrintExam, PrintExamItem

from .answer_key import letter_for
from .constants import OPTIONS

ORDER_LOCK_MESSAGE = (
    "Deneme yayında; soru sırası ve seçimi kilitli. Değiştirmek için önce denemeyi yayından alın."
)
ANSWERED = {"correct_option__in": list(OPTIONS)}
_FROZEN_OPTIONS = ("subject_order", "included_subjects", "exclude_exam_ids", "booklet_kind")


def order_locked(exam) -> bool:
    return bool(exam is not None and getattr(exam, "pk", None) and exam.is_published)


def ensure_order_open(exam) -> None:
    if order_locked(exam):
        raise ValueError(ORDER_LOCK_MESSAGE)


def lock_snapshot(exam) -> dict | None:
    if not order_locked(exam):
        return None
    opts = exam.print_options if isinstance(exam.print_options, dict) else {}
    return {"grade": exam.grade, "opts": dict(opts)}


def hold_locked_order(exam, snap: dict, action: str, posted_ids: list[str]) -> bool:
    """Sırayı etkileyen ayarları geri alır; değişiklik denendiyse True döner."""
    from .assemble import (
        booklet_public_ids,
        exam_grade,
        included_subjects_for_exam,
        normalize_subject_order,
        subject_order_for_exam,
    )

    before = PrintExam(pk=exam.pk, grade=snap["grade"], print_options=snap["opts"])
    tried = action in {"autofill", "autofill_all"}
    tried = tried or exam_grade(exam) != exam_grade(before)
    tried = tried or subject_order_for_exam(exam) != subject_order_for_exam(before)
    tried = tried or set(included_subjects_for_exam(exam)) != set(included_subjects_for_exam(before))
    if posted_ids:
        current = booklet_public_ids(before, "A")
        tried = tried or normalize_subject_order(
            posted_ids, subject_order_for_exam(before)
        ) != current
    exam.grade = snap["grade"]
    opts = dict(exam.print_options) if isinstance(exam.print_options, dict) else {}
    for key in _FROZEN_OPTIONS:
        if key in snap["opts"]:
            opts[key] = snap["opts"][key]
        else:
            opts.pop(key, None)
    exam.print_options = opts
    return tried


def usage_block_message(questions) -> str:
    """Denemede kullanılan soru varsa silmeyi durduran açıklama."""
    titles = list(
        dict.fromkeys(
            PrintExamItem.objects.filter(question__in=questions)
            .order_by("exam__title")
            .values_list("exam__title", flat=True)
        )
    )
    if not titles:
        return ""
    shown = ", ".join(f"«{t}»" for t in titles[:3])
    if len(titles) > 3:
        shown += f" ve {len(titles) - 3} deneme daha"
    return f"Silinmedi: {shown} denemesinde kullanılıyor. Önce denemeden çıkarın."


def refuse_delete(request, questions) -> bool:
    from django.contrib import messages

    blocked = usage_block_message(questions)
    if blocked:
        messages.error(request, blocked)
    return bool(blocked)


def subject_move_block(questions, new_subject_id) -> str:
    """Yayındaki denemedeki sorunun dersi değişirse sıra kayar."""
    title = (
        PrintExamItem.objects.filter(question__in=questions, exam__is_published=True)
        .exclude(question__topic__subject_id=new_subject_id)
        .values_list("exam__title", flat=True)
        .first()
    )
    if not title:
        return ""
    return f"Ders değiştirilemedi: «{title}» denemesi yayında. Önce denemeyi yayından alın."


def missing_answers(exam) -> list[str]:
    from .assemble import ordered_items_for_booklet

    out, last, local = [], None, 0
    for item in ordered_items_for_booklet(exam, "A"):
        q = item.question
        subject = q.topic.subject.name
        if subject != last:
            last, local = subject, 0
        local += 1
        if not letter_for(exam, item.number, q.correct_option or ""):
            out.append(f"{subject} {local}")
    return out


def missing_answers_message(missing: list[str]) -> str:
    shown = ", ".join(missing[:8]) + (" …" if len(missing) > 8 else "")
    return (
        f"{len(missing)} sorunun doğru cevabı eksik ({shown}). "
        "Cevap anahtarını tamamlayın veya sorulara doğru şık girin."
    )
