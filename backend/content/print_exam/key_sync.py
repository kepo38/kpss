"""Cevap anahtarını soruya bağlar: sıra veya doğru şık değişince anahtar izler."""

from __future__ import annotations

from django.db.models.signals import pre_save
from django.dispatch import receiver
from django.utils import timezone

from content.models import PrintExam, PrintExamItem, Question

from .constants import OPTION_SET


def clean_letter(raw) -> str:
    letter = str(raw or "").strip().upper()
    return letter if letter in OPTION_SET else ""


def letters_by_question(exam, items) -> dict[int, str]:
    """Kayıtlı anahtar, soru kimliğine göre."""
    stored = exam.answer_key or {}
    out: dict[int, str] = {}
    for item in items:
        letter = clean_letter(stored.get(str(item.number)))
        if letter:
            out[item.question_id] = letter
    return out


def remap_key(exam, carried: dict[int, str], had_items: bool) -> None:
    """Yeni numaralara taşır; yeni eklenen soru kendi cevabını getirir."""
    if not had_items or not (exam.answer_key or {}):
        return
    new_key: dict[str, str] = {}
    for item in PrintExamItem.objects.filter(exam=exam).select_related("question"):
        letter = carried.get(item.question_id) or clean_letter(item.question.correct_option)
        if letter:
            new_key[str(item.number)] = letter
    exam.answer_key = new_key
    exam.save(update_fields=["answer_key", "updated_at"])


def sync_question_answer(question_id: int, letter: str) -> int:
    """Düzeltilen doğru şıkkı, soruyu kullanan tüm denemelerin anahtarına yazar."""
    letter = clean_letter(letter)
    if not letter:
        return 0
    changed = 0
    for item in PrintExamItem.objects.filter(question_id=question_id).select_related("exam"):
        key = dict(item.exam.answer_key or {})
        if key.get(str(item.number)) == letter:
            continue
        key[str(item.number)] = letter
        PrintExam.objects.filter(pk=item.exam_id).update(
            answer_key=key, updated_at=timezone.now()
        )
        changed += 1
    return changed


@receiver(pre_save, sender=Question, dispatch_uid="print_exam_key_sync")
def _on_question_save(sender, instance, raw=False, update_fields=None, **kwargs):
    if raw or not instance.pk or instance._state.adding:
        return
    if update_fields is not None and "correct_option" not in update_fields:
        return
    letter = clean_letter(instance.correct_option)
    if not letter:
        return
    if not PrintExamItem.objects.filter(question_id=instance.pk).exists():
        return
    old = Question.objects.filter(pk=instance.pk).values_list("correct_option", flat=True).first()
    if old is not None and clean_letter(old) != letter:
        sync_question_answer(instance.pk, letter)
