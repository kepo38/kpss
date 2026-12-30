"""Deneme formundaki soru seçimini kayıtlı seçimle birleştirir."""

from __future__ import annotations

from django.db.models import Q

from content.models import PrintExam, PrintExamItem, Question

from .assemble import normalize_subject_order, subject_order_for_exam
from .bank import bank_for_grade

BASE_FIELD = "base_ids"


def split(raw: str) -> list[str]:
    return list(dict.fromkeys((raw or "").replace(",", " ").split()))


def stored_ids(exam) -> list[str]:
    if exam is None or not exam.pk:
        return []
    return list(
        PrintExamItem.objects.filter(exam=exam).order_by("number")
        .values_list("question__public_id", flat=True)
    )


def has_base(post) -> bool:
    return BASE_FIELD in post


def merge_ids(base: list[str], posted: list[str], current: list[str]) -> list[str]:
    """Form açıldıktan sonra değişen kayıtlı sırayı korur, formdaki ekleme ve çıkarmayı uygular."""
    if current == base:
        return list(posted)
    in_base, in_posted = set(base), set(posted)
    removed = in_base - in_posted
    added = [pid for pid in posted if pid not in in_base]
    kept = [pid for pid in posted if pid in in_base]
    if kept != [pid for pid in base if pid in in_posted]:
        # Kullanıcı sırayı formda elle değiştirdi.
        outside = [pid for pid in current if pid not in in_base and pid not in in_posted]
        gone = in_base - set(current)
        return [pid for pid in posted if pid not in gone] + outside
    out = [pid for pid in current if pid not in removed]
    return out + [pid for pid in added if pid not in out]


def form_ids(exam, post, posted: list[str]) -> list[str]:
    if not has_base(post) or not exam.pk:
        return posted
    order = subject_order_for_exam(exam)
    base = normalize_subject_order(split(post.get(BASE_FIELD)), order)
    current = normalize_subject_order(stored_ids(exam), order)
    return merge_ids(base, normalize_subject_order(posted, order), current)


def usable_ids(exam, ids: list[str]) -> list[str]:
    """Yalnızca denemenin sınıf havuzundan alınabilecek sorular."""
    held = list(PrintExamItem.objects.filter(exam=exam).values_list("question_id", flat=True)) if exam.pk else []
    ok = set(
        Question.objects.filter(
            Q(is_published=True) | Q(pk__in=held),
            public_id__in=ids,
            topic__subject__content_bank=bank_for_grade(exam.grade),
        ).values_list("public_id", flat=True)
    )
    return [pid for pid in ids if pid in ok]


def discard_unsaved(exam, saved) -> None:
    """Reddedilen kayıtta yüklenen dosyaları bırakır; yazılanlar formda kalır."""
    for name in ("optical_logo", "front_cover_image", "back_cover_image"):
        setattr(exam, name, getattr(saved, name) if saved is not None else None)


def saved_copy(exam):
    return PrintExam.objects.filter(pk=exam.pk).first() if exam is not None and exam.pk else None


def form_context(exam, request) -> dict:
    saved = saved_copy(exam)
    base = " ".join(stored_ids(exam))
    if request.method == "POST" and has_base(request.POST):
        base = " ".join(split(request.POST.get(BASE_FIELD)))
    return {
        "base_ids": base,
        "saved_grade": saved.grade if saved is not None and not saved.is_published else "",
    }
