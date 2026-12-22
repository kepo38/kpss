"""Ders kotası ve havuzdan kontrollü soru doldurma."""

from __future__ import annotations

import random

from content.models import PrintExam, PrintExamItem, Question

from .bank import ilkokul_questions
from .booklet import replace_exam_questions
from .constants import MAX_QUESTIONS, OPTION_SET
from .difficulty import LEVELS, MEDIUM, target_counts

# Demo kitapçık kotası. Ekrandaki Fen 10 değil; mevcut 4. sınıf dağılımı.
SUBJECT_TARGETS: tuple[tuple[str, str, int], ...] = (
    ("ilk-turkce", "Türkçe", 15),
    ("ilk-matematik", "Matematik", 15),
    ("ilk-fen", "Fen Bilimleri", 15),
    ("ilk-sosyal", "Sosyal Bilgiler", 10),
    ("ilk-din", "Din Kültürü", 5),
    ("ilk-ingilizce", "İngilizce", 5),
)

_TARGET_BY_SLUG = {slug: target for slug, _name, target in SUBJECT_TARGETS}


def _published_for_slug(slug: str):
    return (
        ilkokul_questions()
        .filter(is_published=True, topic__subject__slug=slug)
        .order_by("topic__sort_order", "id")
    )


def subject_cards(
    exam: PrintExam | None, selected_public_ids: list[str] | None = None
) -> list[dict]:
    selected_by_slug: dict[str, list[Question]] = {slug: [] for slug, _n, _t in SUBJECT_TARGETS}
    if selected_public_ids is not None:
        by_id = {
            question.public_id: question
            for question in Question.objects.filter(
                public_id__in=selected_public_ids
            ).select_related("topic", "topic__subject")
        }
        for pid in selected_public_ids:
            question = by_id.get(pid)
            if question is None:
                continue
            slug = question.topic.subject.slug
            selected_by_slug.setdefault(slug, []).append(question)
    elif exam is not None and getattr(exam, "pk", None):
        items = (
            PrintExamItem.objects.filter(exam=exam)
            .select_related("question", "question__topic", "question__topic__subject")
            .order_by("number")
        )
        for item in items:
            slug = item.question.topic.subject.slug
            selected_by_slug.setdefault(slug, []).append(item.question)

    cards = []
    for slug, name, target in SUBJECT_TARGETS:
        pool = list(_published_for_slug(slug)[:80])
        pool_count = _published_for_slug(slug).count()
        chosen = selected_by_slug.get(slug) or []
        selected_ids = {q.public_id for q in chosen}
        cards.append(
            {
                "slug": slug,
                "name": name,
                "target": target,
                "pool_count": pool_count,
                "selected_count": len(chosen),
                "missing": max(0, target - len(chosen)),
                "pool_short": max(0, target - pool_count),
                "questions": pool,
                "selected_ids": selected_ids,
            }
        )
    return cards


def _ids_by_subject(exam: PrintExam | None) -> dict[str, list[str]]:
    grouped = {slug: [] for slug, _n, _t in SUBJECT_TARGETS}
    if exam is None or not getattr(exam, "pk", None):
        return grouped
    items = (
        PrintExamItem.objects.filter(exam=exam)
        .select_related("question__topic__subject")
        .order_by("number")
    )
    for item in items:
        grouped.setdefault(item.question.topic.subject.slug, []).append(
            item.question.public_id
        )
    return grouped


def autofill_question_ids(
    exam: PrintExam, subject_slug: str | None = None, current_kind: str = "A"
) -> list[str]:
    """Seçili soruları korur; eksik kotayı yayınlı havuzdan tamamlar. Dönüş A sırasıdır."""
    grouped = _ids_by_subject(exam)
    if (current_kind or "A").upper() == "B":
        for slug, ids in list(grouped.items()):
            grouped[slug] = list(reversed(ids))
    slugs = [subject_slug] if subject_slug else [slug for slug, _n, _t in SUBJECT_TARGETS]
    for slug in slugs:
        if slug not in _TARGET_BY_SLUG:
            continue
        target = _TARGET_BY_SLUG[slug]
        have = list(grouped.get(slug) or [])
        seen = set(have)
        if len(have) < target:
            chosen = _questions_by_ids(
                [pid for ids in grouped.values() for pid in ids]
            )
            others = sum(
                len(ids) for other, ids in grouped.items() if other != slug
            )
            final_n = min(MAX_QUESTIONS, others + target)
            pool = list(_published_for_slug(slug))
            while len(have) < target:
                question = _pick_for_mix(pool, seen, chosen, final_n)
                if question is None:
                    break
                have.append(question.public_id)
                seen.add(question.public_id)
                chosen.append(question)
        grouped[slug] = have[:target] if len(have) > target and subject_slug is None else have

    ordered: list[str] = []
    for slug, _name, _target in SUBJECT_TARGETS:
        ordered.extend(grouped.get(slug) or [])
    known = {slug for slug, _name, _target in SUBJECT_TARGETS}
    for slug, ids in grouped.items():
        if slug not in known:
            ordered.extend(ids)
    return ordered[:MAX_QUESTIONS]


def _questions_by_ids(public_ids: list[str]) -> list[Question]:
    by_id = {
        question.public_id: question
        for question in Question.objects.filter(public_id__in=public_ids)
    }
    return [by_id[pid] for pid in public_ids if pid in by_id]


def _pick_for_mix(
    pool: list[Question],
    seen: set[str],
    chosen: list[Question],
    final_n: int,
) -> Question | None:
    targets = target_counts(final_n)
    have = {level: 0 for level in LEVELS}
    for question in chosen:
        level = question.difficulty if question.difficulty in LEVELS else MEDIUM
        have[level] += 1
    best = None
    best_need = None
    for question in pool:
        if question.public_id in seen:
            continue
        level = question.difficulty if question.difficulty in LEVELS else MEDIUM
        need = targets[level] - have[level]
        if best is None or need > best_need:
            best = question
            best_need = need
    return best


def normalize_subject_order(public_ids: list[str]) -> list[str]:
    """Kayıtta dersler müfredat sırasında kalır; ders içi seçim sırası korunur."""
    by_id = {
        q.public_id: q
        for q in Question.objects.filter(public_id__in=public_ids).select_related(
            "topic__subject"
        )
    }
    grouped: dict[str, list[str]] = {slug: [] for slug, _n, _t in SUBJECT_TARGETS}
    extra: list[str] = []
    seen: set[str] = set()
    for pid in public_ids:
        if pid in seen:
            continue
        seen.add(pid)
        question = by_id.get(pid)
        if question is None:
            continue
        slug = question.topic.subject.slug
        if slug in grouped:
            grouped[slug].append(pid)
        else:
            extra.append(pid)
    ordered: list[str] = []
    for slug, _name, _target in SUBJECT_TARGETS:
        ordered.extend(grouped[slug])
    ordered.extend(extra)
    return ordered[:MAX_QUESTIONS]


def _reverse_within_subjects(public_ids: list[str]) -> list[str]:
    by_id = {
        q.public_id: q
        for q in Question.objects.filter(public_id__in=public_ids).select_related(
            "topic__subject"
        )
    }
    grouped: dict[str, list[str]] = {slug: [] for slug, _n, _t in SUBJECT_TARGETS}
    extra: list[str] = []
    for pid in public_ids:
        question = by_id.get(pid)
        if question is None:
            continue
        slug = question.topic.subject.slug
        if slug in grouped:
            grouped[slug].append(pid)
        else:
            extra.append(pid)
    ordered: list[str] = []
    for slug, _name, _target in SUBJECT_TARGETS:
        ordered.extend(reversed(grouped[slug]))
    ordered.extend(extra)
    return ordered


def apply_booklet_kind(
    public_ids: list[str], kind: str, previous_kind: str = "A"
) -> list[str]:
    """Eski B kaydını A sırasına döndürür. Yeni kayıtlarda A düzeni saklanır."""
    if not public_ids:
        return public_ids
    had_b = (previous_kind or "A").upper() == "B"
    if had_b and (kind or "A").upper() != "B":
        return _reverse_within_subjects(public_ids)
    if had_b:
        return _reverse_within_subjects(public_ids)
    return public_ids


def restore_canonical_a_ids(public_ids: list[str], previous_kind: str) -> list[str]:
    """Kayıtlı sıra her zaman A olsun; eski B kaydı ters çevrilerek düzeltilir."""
    if (previous_kind or "A").upper() == "B":
        return _reverse_within_subjects(public_ids)
    return public_ids


def _stable_shuffle(ids: list[str], seed: str) -> list[str]:
    if len(ids) < 2:
        return list(ids)
    out = list(ids)
    random.Random(seed).shuffle(out)
    if out == ids:
        out = out[1:] + out[:1]
    return out


def booklet_public_ids(exam: PrintExam, kind: str = "A") -> list[str]:
    """A kayıt sırası; B aynı soruları ders içinde sabit karışık sıraya dizer."""
    items = list(
        PrintExamItem.objects.filter(exam=exam)
        .select_related("question", "question__topic", "question__topic__subject")
        .order_by("number")
    )
    grouped: dict[str, list[str]] = {slug: [] for slug, _n, _t in SUBJECT_TARGETS}
    extra: list[str] = []
    for item in items:
        slug = item.question.topic.subject.slug
        if slug in grouped:
            grouped[slug].append(item.question.public_id)
        else:
            extra.append(item.question.public_id)
    want_b = (kind or "A").upper() == "B"
    token = (exam.public_token or str(exam.pk or "0")).strip()
    ordered: list[str] = []
    for slug, _name, _target in SUBJECT_TARGETS:
        ids = grouped[slug]
        if want_b:
            ids = _stable_shuffle(ids, f"{token}:B:{slug}")
        ordered.extend(ids)
    if want_b:
        extra = _stable_shuffle(extra, f"{token}:B:extra")
    ordered.extend(extra)
    if want_b:
        from .layout import apply_custom_b_order

        ordered = apply_custom_b_order(exam, ordered)
    return ordered


def ordered_items_for_booklet(exam: PrintExam, kind: str = "A") -> list[PrintExamItem]:
    by_pid = {
        item.question.public_id: item
        for item in PrintExamItem.objects.filter(exam=exam).select_related(
            "question",
            "question__topic",
            "question__topic__subject",
            "question__scenario",
        )
    }
    return [by_pid[pid] for pid in booklet_public_ids(exam, kind) if pid in by_pid]


def replace_questions_preserving_key(exam: PrintExam, public_ids: list[str]) -> int:
    """Sırayı yeniler; cevap anahtarını soru kimliğine göre taşır."""
    old_items = list(
        PrintExamItem.objects.filter(exam=exam).select_related("question")
    )
    old_key = dict(exam.answer_key or {})
    letter_by_pid: dict[str, str] = {}
    for item in old_items:
        letter = str(old_key.get(str(item.number)) or item.question.correct_option or "")
        letter = letter.strip().upper()
        if letter in OPTION_SET:
            letter_by_pid[item.question.public_id] = letter
    count = replace_exam_questions(exam, public_ids)
    new_key: dict[str, str] = {}
    for item in PrintExamItem.objects.filter(exam=exam).select_related("question"):
        letter = letter_by_pid.get(item.question.public_id) or (
            item.question.correct_option or ""
        )
        letter = str(letter).strip().upper()
        if letter in OPTION_SET:
            new_key[str(item.number)] = letter
    exam.answer_key = new_key
    exam.save(update_fields=["answer_key", "updated_at"])
    return count
