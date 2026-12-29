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


def clamp_subject_count(value, default: int) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(MAX_QUESTIONS, count))


def subject_counts_for_exam(exam: PrintExam | None) -> dict[str, int]:
    counts = dict(_TARGET_BY_SLUG)
    stored = None
    if exam is not None and isinstance(getattr(exam, "print_options", None), dict):
        stored = exam.print_options.get("subject_counts")
    if isinstance(stored, dict):
        for slug, default in list(counts.items()):
            if slug in stored:
                counts[slug] = clamp_subject_count(stored.get(slug), default)
    return counts


def subject_counts_from_post(post) -> dict[str, int] | None:
    if (post.get("subject_counts_present") or "") != "1":
        return None
    counts = dict(_TARGET_BY_SLUG)
    for slug, default in list(counts.items()):
        counts[slug] = clamp_subject_count(post.get(f"subject_count_{slug}"), default)
    return counts


def _exam_id_list(raw) -> list[int]:
    out: list[int] = []
    seen: set[int] = set()
    for item in _slug_items(raw) if not isinstance(raw, (list, tuple)) else raw:
        try:
            exam_id = int(item)
        except (TypeError, ValueError):
            continue
        if exam_id > 0 and exam_id not in seen:
            out.append(exam_id)
            seen.add(exam_id)
    return out


def exclude_exam_ids_for_exam(exam: PrintExam | None) -> list[int]:
    stored = getattr(exam, "print_options", None) if exam is not None else None
    raw = stored.get("exclude_exam_ids") if isinstance(stored, dict) else None
    ids = _exam_id_list(raw or [])
    current = getattr(exam, "pk", None) if exam is not None else None
    if current:
        ids = [exam_id for exam_id in ids if exam_id != current]
    known = set(PrintExam.objects.filter(pk__in=ids).values_list("pk", flat=True))
    return [exam_id for exam_id in ids if exam_id in known]


def exclude_exam_ids_from_post(post, exam: PrintExam | None = None) -> list[int] | None:
    if (post.get("exclude_exams_present") or "") != "1":
        return None
    if hasattr(post, "getlist"):
        raw = post.getlist("exclude_exam")
    else:
        raw = post.get("exclude_exam")
    ids = _exam_id_list(raw or [])
    current = getattr(exam, "pk", None) if exam is not None else None
    if current:
        ids = [exam_id for exam_id in ids if exam_id != current]
    known = set(PrintExam.objects.filter(pk__in=ids).values_list("pk", flat=True))
    return [exam_id for exam_id in ids if exam_id in known]


def public_ids_used_in_exams(exam_ids: list[int]) -> set[str]:
    if not exam_ids:
        return set()
    return set(
        PrintExamItem.objects.filter(exam_id__in=exam_ids).values_list(
            "question__public_id", flat=True
        )
    )


def drop_questions_used_in_exams(public_ids: list[str], exam_ids: list[int]) -> list[str]:
    blocked = public_ids_used_in_exams(exam_ids)
    if not blocked:
        return list(public_ids)
    return [pid for pid in public_ids if pid not in blocked]


def prior_exams_for_form(exam: PrintExam | None) -> list[PrintExam]:
    qs = PrintExam.objects.order_by("-id")
    if exam is not None and getattr(exam, "pk", None):
        qs = qs.exclude(pk=exam.pk)
    return list(qs[:80])


def _usage_exam_ids(question_ids: list[int], current_exam_id: int | None) -> dict[int, str]:
    grouped: dict[int, list[str]] = {}
    if not question_ids:
        return {}
    rows = PrintExamItem.objects.filter(question_id__in=question_ids).values_list(
        "question_id", "exam_id"
    )
    for question_id, exam_id in rows:
        if current_exam_id and exam_id == current_exam_id:
            continue
        grouped.setdefault(question_id, []).append(str(exam_id))
    return {qid: ",".join(ids) for qid, ids in grouped.items()}


DEFAULT_SUBJECT_SLUGS: tuple[str, ...] = tuple(slug for slug, _n, _t in SUBJECT_TARGETS)
_NAME_BY_SLUG = {slug: name for slug, name, _t in SUBJECT_TARGETS}


def _slug_items(raw) -> list[str]:
    if isinstance(raw, str):
        return [p.strip() for p in raw.replace("\n", ",").split(",") if p.strip()]
    if isinstance(raw, (list, tuple)):
        return [str(p or "").strip() for p in raw]
    return []


def normalize_subject_slugs(raw) -> list[str]:
    """Bilinen ders slug'larını tekilleştirir; eksikleri müfredat sırasıyla tamamlar."""
    known = set(DEFAULT_SUBJECT_SLUGS)
    out: list[str] = []
    seen: set[str] = set()
    for slug in _slug_items(raw):
        if slug in known and slug not in seen:
            out.append(slug)
            seen.add(slug)
    for slug in DEFAULT_SUBJECT_SLUGS:
        if slug not in seen:
            out.append(slug)
    return out


def normalize_included_subjects(raw) -> list[str]:
    """İşaretli dersler. Kayıt yoksa tüm dersler seçilidir; boş liste hiçbir dersi almaz."""
    if raw is None:
        return list(DEFAULT_SUBJECT_SLUGS)
    known = set(DEFAULT_SUBJECT_SLUGS)
    out: list[str] = []
    seen: set[str] = set()
    for slug in _slug_items(raw):
        if slug in known and slug not in seen:
            out.append(slug)
            seen.add(slug)
    return out


def included_subjects_for_exam(exam: PrintExam | None) -> list[str]:
    stored = getattr(exam, "print_options", None) if exam is not None else None
    if not isinstance(stored, dict) or "included_subjects" not in stored:
        return list(DEFAULT_SUBJECT_SLUGS)
    return normalize_included_subjects(stored.get("included_subjects"))


def included_subjects_from_post(post) -> list[str] | None:
    if post.get("included_subjects_present") != "1":
        return None
    if hasattr(post, "getlist"):
        raw = post.getlist("include_subject")
    else:
        raw = post.get("include_subject")
    return normalize_included_subjects(raw if raw is not None else [])


def subject_is_included(exam: PrintExam | None, slug: str) -> bool:
    if slug not in DEFAULT_SUBJECT_SLUGS:
        return True
    return slug in included_subjects_for_exam(exam)


def drop_excluded_subject_ids(public_ids: list[str], included: list[str]) -> list[str]:
    """Tiki kalkmış ilkokul dersinin sorularını denemeden çıkarır."""
    allowed = set(included)
    known = set(DEFAULT_SUBJECT_SLUGS)
    by_id = {
        question.public_id: question
        for question in Question.objects.filter(public_id__in=public_ids).select_related(
            "topic__subject"
        )
    }
    kept: list[str] = []
    for pid in public_ids:
        question = by_id.get(pid)
        if question is None:
            continue
        slug = question.topic.subject.slug
        if slug in known and slug not in allowed:
            continue
        kept.append(pid)
    return kept


def subject_order_for_exam(exam: PrintExam | None) -> list[str]:
    stored = getattr(exam, "print_options", None) if exam is not None else None
    raw = stored.get("subject_order") if isinstance(stored, dict) else None
    return normalize_subject_slugs(raw)


def subject_order_rows(exam: PrintExam | None) -> list[dict]:
    included = set(included_subjects_for_exam(exam))
    return [
        {
            "slug": slug,
            "name": _NAME_BY_SLUG.get(slug, slug),
            "included": slug in included,
        }
        for slug in subject_order_for_exam(exam)
    ]


def _slug_sequence(subject_order: list[str] | None = None) -> list[str]:
    return normalize_subject_slugs(subject_order)


def _published_for_slug(slug: str, exclude_public_ids: set[str] | None = None):
    qs = ilkokul_questions().filter(is_published=True, topic__subject__slug=slug)
    if exclude_public_ids:
        qs = qs.exclude(public_id__in=exclude_public_ids)
    return qs.order_by("topic__sort_order", "id")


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
    names = {slug: name for slug, name, _target in SUBJECT_TARGETS}
    counts = subject_counts_for_exam(exam)
    included = set(included_subjects_for_exam(exam))
    blocked = public_ids_used_in_exams(exclude_exam_ids_for_exam(exam))
    current_id = getattr(exam, "pk", None) if exam is not None else None
    for slug in subject_order_for_exam(exam):
        name = names[slug]
        target = counts.get(slug, _TARGET_BY_SLUG[slug])
        rows = list(_published_for_slug(slug))
        available = [question for question in rows if question.public_id not in blocked]
        held = [question for question in rows if question.public_id in blocked]
        pool = (available + held)[:80]
        usage = _usage_exam_ids([question.id for question in pool], current_id)
        for question in pool:
            question.used_exam_ids = usage.get(question.id, "")
        pool_count = len(available)
        chosen = selected_by_slug.get(slug) or []
        selected_ids = {q.public_id for q in chosen}
        on = slug in included
        cards.append(
            {
                "slug": slug,
                "name": name,
                "target": target,
                "included": on,
                "pool_count": pool_count,
                "blocked_ids": blocked,
                "selected_count": len(chosen) if on else 0,
                "missing": max(0, target - len(chosen)) if on else 0,
                "extra": max(0, len(chosen) - target) if on else 0,
                "pool_short": max(0, target - pool_count) if on else 0,
                "questions": pool,
                "selected_ids": selected_ids if on else set(),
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
    included = set(included_subjects_for_exam(exam))
    counts = subject_counts_for_exam(exam)
    blocked = public_ids_used_in_exams(exclude_exam_ids_for_exam(exam))
    for slug in list(grouped):
        if slug not in included:
            grouped[slug] = []
        elif blocked:
            grouped[slug] = [pid for pid in grouped[slug] if pid not in blocked]
    slugs = [subject_slug] if subject_slug else [slug for slug, _n, _t in SUBJECT_TARGETS]
    for slug in slugs:
        if slug not in _TARGET_BY_SLUG or slug not in included:
            continue
        target = counts.get(slug, _TARGET_BY_SLUG[slug])
        have = list(grouped.get(slug) or [])
        if len(have) > target:
            have = _trim_ids_to_mix(have, target)
        seen = set(have)
        if len(have) < target:
            chosen = _questions_by_ids(have)
            pool = list(_published_for_slug(slug, blocked))
            while len(have) < target:
                question = _pick_for_mix(pool, seen, chosen, target)
                if question is None:
                    break
                have.append(question.public_id)
                seen.add(question.public_id)
                chosen.append(question)
        grouped[slug] = have

    ordered: list[str] = []
    for slug in subject_order_for_exam(exam):
        ordered.extend(grouped.get(slug) or [])
    known = set(DEFAULT_SUBJECT_SLUGS)
    for slug, ids in grouped.items():
        if slug not in known:
            ordered.extend(ids)
    return ordered[:MAX_QUESTIONS]


def _trim_ids_to_mix(public_ids: list[str], target: int) -> list[str]:
    if target <= 0:
        return []
    questions = _questions_by_ids(public_ids)
    want = target_counts(target)
    have = {level: 0 for level in LEVELS}
    kept: list[str] = []
    leftover: list[Question] = []
    for question in questions:
        level = question.difficulty if question.difficulty in LEVELS else MEDIUM
        if have[level] < want[level] and len(kept) < target:
            kept.append(question.public_id)
            have[level] += 1
        else:
            leftover.append(question)
    for question in leftover:
        if len(kept) >= target:
            break
        kept.append(question.public_id)
    return kept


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
    subject_n: int,
) -> Question | None:
    targets = target_counts(subject_n)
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


def normalize_subject_order(
    public_ids: list[str], subject_order: list[str] | None = None
) -> list[str]:
    """Kayıtta dersler deneme sırasına dizilir; ders içi seçim sırası korunur."""
    by_id = {
        q.public_id: q
        for q in Question.objects.filter(public_id__in=public_ids).select_related(
            "topic__subject"
        )
    }
    grouped: dict[str, list[str]] = {slug: [] for slug in DEFAULT_SUBJECT_SLUGS}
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
    for slug in _slug_sequence(subject_order):
        ordered.extend(grouped[slug])
    ordered.extend(extra)
    return ordered[:MAX_QUESTIONS]


def _reverse_within_subjects(
    public_ids: list[str], subject_order: list[str] | None = None
) -> list[str]:
    by_id = {
        q.public_id: q
        for q in Question.objects.filter(public_id__in=public_ids).select_related(
            "topic__subject"
        )
    }
    grouped: dict[str, list[str]] = {slug: [] for slug in DEFAULT_SUBJECT_SLUGS}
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
    for slug in _slug_sequence(subject_order):
        ordered.extend(reversed(grouped[slug]))
    ordered.extend(extra)
    return ordered


def apply_booklet_kind(
    public_ids: list[str],
    kind: str,
    previous_kind: str = "A",
    subject_order: list[str] | None = None,
) -> list[str]:
    """Eski B kaydını A sırasına döndürür. Yeni kayıtlarda A düzeni saklanır."""
    if not public_ids:
        return public_ids
    had_b = (previous_kind or "A").upper() == "B"
    if had_b and (kind or "A").upper() != "B":
        return _reverse_within_subjects(public_ids, subject_order)
    if had_b:
        return _reverse_within_subjects(public_ids, subject_order)
    return public_ids


def restore_canonical_a_ids(
    public_ids: list[str],
    previous_kind: str,
    subject_order: list[str] | None = None,
) -> list[str]:
    """Kayıtlı sıra her zaman A olsun; eski B kaydı ters çevrilerek düzeltilir."""
    if (previous_kind or "A").upper() == "B":
        return _reverse_within_subjects(public_ids, subject_order)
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
    grouped: dict[str, list[str]] = {slug: [] for slug in DEFAULT_SUBJECT_SLUGS}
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
    for slug in subject_order_for_exam(exam):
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
