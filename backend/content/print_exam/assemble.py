"""Ders kotası ve havuzdan kontrollü soru doldurma."""

from __future__ import annotations

import random

from content.models import PrintExam, PrintExamItem, Question

from .bank import ilkokul_questions
from .booklet import replace_exam_questions
from .constants import MAX_QUESTIONS, OPTION_SET
from .difficulty import LEVELS, MEDIUM, target_counts
from .exam_guard import ANSWERED
from .key_sync import clean_letter
from .package_fill import fill_for_exam, trim_for_package
from .week_lock import filter_questions, package_of, split_ids

# Demo kitapçık kotası. Ekrandaki Fen 10 değil; mevcut 4. sınıf dağılımı.
SUBJECT_TARGETS: tuple[tuple[str, str, int], ...] = (
    ("ilk-turkce", "Türkçe", 15),
    ("ilk-matematik", "Matematik", 15),
    ("ilk-fen", "Fen Bilimleri", 15),
    ("ilk-sosyal", "Sosyal Bilgiler", 10),
    ("ilk-din", "Din Kültürü", 5),
    ("ilk-ingilizce", "İngilizce", 5),
)

GRADE3_SUBJECT_TARGETS: tuple[tuple[str, str, int], ...] = (
    ("ilk3-turkce", "Türkçe", 15),
    ("ilk3-matematik", "Matematik", 15),
    ("ilk3-fen", "Fen Bilimleri", 15),
    ("ilk3-hayat", "Hayat Bilgisi", 15),
    ("ilk3-ingilizce", "İngilizce", 5),
)

_TARGET_BY_SLUG = {slug: target for slug, _name, target in SUBJECT_TARGETS}


def exam_grade(exam: PrintExam | None) -> int:
    try:
        value = int(getattr(exam, "grade", None) or 4)
    except (TypeError, ValueError):
        value = 4
    return 3 if value == 3 else 4


def subject_targets(grade: int = 4) -> tuple[tuple[str, str, int], ...]:
    return GRADE3_SUBJECT_TARGETS if int(grade or 4) == 3 else SUBJECT_TARGETS


def _slugs_for(grade: int = 4) -> tuple[str, ...]:
    return tuple(slug for slug, _name, _target in subject_targets(grade))


def _targets_map(grade: int = 4) -> dict[str, int]:
    return {slug: target for slug, _name, target in subject_targets(grade)}


def _names_map(grade: int = 4) -> dict[str, str]:
    return {slug: name for slug, name, _target in subject_targets(grade)}


def clamp_subject_count(value, default: int) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(MAX_QUESTIONS, count))


def subject_counts_for_exam(exam: PrintExam | None, grade: int | None = None) -> dict[str, int]:
    use_grade = exam_grade(exam) if grade is None else (3 if int(grade) == 3 else 4)
    counts = dict(_targets_map(use_grade))
    stored = None
    if exam is not None and isinstance(getattr(exam, "print_options", None), dict):
        stored = exam.print_options.get("subject_counts")
    if isinstance(stored, dict):
        for slug, default in list(counts.items()):
            if slug in stored:
                counts[slug] = clamp_subject_count(stored.get(slug), default)
    return counts


def subject_counts_from_post(post, grade: int = 4) -> dict[str, int] | None:
    if (post.get("subject_counts_present") or "") != "1":
        return None
    counts = dict(_targets_map(grade))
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


def prior_exams_for_form(exam: PrintExam | None, grade: int | None = None) -> list[PrintExam]:
    qs = PrintExam.objects.order_by("-id")
    use_grade = exam_grade(exam) if grade is None else (3 if int(grade) == 3 else 4)
    if use_grade == 3:
        qs = qs.filter(grade=3)
    else:
        qs = qs.exclude(grade=3)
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


def normalize_subject_slugs(raw, grade: int = 4) -> list[str]:
    """Bilinen ders slug'larını tekilleştirir; eksikleri müfredat sırasıyla tamamlar."""
    defaults = _slugs_for(grade)
    known = set(defaults)
    out: list[str] = []
    seen: set[str] = set()
    for slug in _slug_items(raw):
        if slug in known and slug not in seen:
            out.append(slug)
            seen.add(slug)
    for slug in defaults:
        if slug not in seen:
            out.append(slug)
    return out


def normalize_included_subjects(raw, grade: int = 4) -> list[str]:
    """İşaretli dersler. Kayıt yoksa tüm dersler seçilidir; boş liste hiçbir dersi almaz."""
    defaults = _slugs_for(grade)
    if raw is None:
        return list(defaults)
    known = set(defaults)
    out: list[str] = []
    seen: set[str] = set()
    for slug in _slug_items(raw):
        if slug in known and slug not in seen:
            out.append(slug)
            seen.add(slug)
    return out


def included_subjects_for_exam(exam: PrintExam | None) -> list[str]:
    grade = exam_grade(exam)
    stored = getattr(exam, "print_options", None) if exam is not None else None
    if not isinstance(stored, dict) or "included_subjects" not in stored:
        return list(_slugs_for(grade))
    return normalize_included_subjects(stored.get("included_subjects"), grade)


def included_subjects_from_post(post, grade: int = 4) -> list[str] | None:
    if post.get("included_subjects_present") != "1":
        return None
    if hasattr(post, "getlist"):
        raw = post.getlist("include_subject")
    else:
        raw = post.get("include_subject")
    return normalize_included_subjects(raw if raw is not None else [], grade)


def subject_is_included(exam: PrintExam | None, slug: str) -> bool:
    if slug not in _slugs_for(exam_grade(exam)):
        return True
    return slug in included_subjects_for_exam(exam)


def drop_excluded_subject_ids(public_ids: list[str], included: list[str]) -> list[str]:
    """Tiki kalkmış ilkokul dersinin sorularını denemeden çıkarır."""
    allowed = set(included)
    known = set(DEFAULT_SUBJECT_SLUGS) | set(_slugs_for(3))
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
    return normalize_subject_slugs(raw, exam_grade(exam))


def subject_order_rows(exam: PrintExam | None) -> list[dict]:
    included = set(included_subjects_for_exam(exam))
    names = _names_map(exam_grade(exam))
    return [
        {
            "slug": slug,
            "name": names.get(slug, slug),
            "included": slug in included,
        }
        for slug in subject_order_for_exam(exam)
    ]


def _slug_sequence(subject_order: list[str] | None = None, grade: int = 4) -> list[str]:
    return normalize_subject_slugs(subject_order, grade)


def _published_for_slug(slug: str, exclude_public_ids: set[str] | None = None):
    grade = 3 if str(slug).startswith("ilk3-") else 4
    qs = ilkokul_questions(grade).filter(is_published=True, topic__subject__slug=slug)
    if exclude_public_ids:
        qs = qs.exclude(public_id__in=exclude_public_ids)
    return qs.order_by("topic__sort_order", "id")


def subject_cards(
    exam: PrintExam | None, selected_public_ids: list[str] | None = None
) -> list[dict]:
    grade = exam_grade(exam)
    targets = subject_targets(grade)
    selected_by_slug: dict[str, list[Question]] = {slug: [] for slug, _n, _t in targets}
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
    names = _names_map(grade)
    target_map = _targets_map(grade)
    counts = subject_counts_for_exam(exam)
    included = set(included_subjects_for_exam(exam))
    blocked = public_ids_used_in_exams(exclude_exam_ids_for_exam(exam))
    current_id = getattr(exam, "pk", None) if exam is not None else None
    packaged = package_of(exam) is not None
    for slug in subject_order_for_exam(exam):
        name = names[slug]
        target = counts.get(slug, target_map[slug])
        rows = filter_questions(exam, _published_for_slug(slug))
        available = [question for question in rows if question.public_id not in blocked]
        held = [question for question in rows if question.public_id in blocked]
        pool = (available + held)[:80]
        if packaged and len(available) > 80:
            kept_ids = {q.public_id for q in selected_by_slug.get(slug) or []}
            pool = sorted(available, key=lambda q: q.public_id not in kept_ids)[:80]
        # Denemede olup sonradan yayından kalkan soru seçili kalsın.
        pool = [q for q in selected_by_slug.get(slug) or [] if not q.is_published] + pool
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
    grouped = {slug: [] for slug, _n, _t in subject_targets(exam_grade(exam))}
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


def _group_ids(exam: PrintExam, public_ids: list[str]) -> dict[str, list[str]]:
    grouped = {slug: [] for slug in _slugs_for(exam_grade(exam))}
    slugs = dict(
        Question.objects.filter(public_id__in=public_ids).values_list("public_id", "topic__subject__slug")
    )
    for pid in dict.fromkeys(public_ids):
        if pid in slugs:
            grouped.setdefault(slugs[pid], []).append(pid)
    return grouped


def autofill_question_ids(
    exam: PrintExam, subject_slug: str | None = None, current_kind: str = "A",
    selected: list[str] | None = None,
) -> list[str]:
    """Seçili soruları korur; eksik kotayı yayınlı havuzdan tamamlar. Dönüş A sırasıdır."""
    grouped = _ids_by_subject(exam) if selected is None else _group_ids(exam, selected)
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
    grade = exam_grade(exam)
    target_map = _targets_map(grade)
    package = package_of(exam)
    if package:
        grouped = {slug: split_ids(exam, ids)[0] for slug, ids in grouped.items()}
    slugs = [subject_slug] if subject_slug else [slug for slug, _n, _t in subject_targets(grade)]
    for slug in slugs:
        if slug not in target_map or slug not in included:
            continue
        target = counts.get(slug, target_map[slug])
        have = list(grouped.get(slug) or [])
        if package:
            chosen = _questions_by_ids(have)
            if len(chosen) > target:
                grouped[slug] = trim_for_package(package, chosen, target)
            else:
                pool = list(_published_for_slug(slug, blocked).filter(**ANSWERED))
                grouped[slug] = [
                    q.public_id for q in fill_for_exam(exam, package, pool, chosen, target, slug)
                ]
            continue
        if len(have) > target:
            have = _trim_ids_to_mix(have, target)
        seen = set(have)
        if len(have) < target:
            chosen = _questions_by_ids(have)
            pool = list(_published_for_slug(slug, blocked).filter(**ANSWERED))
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
    known = set(_slugs_for(exam_grade(exam)))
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


def _grade_from_order(subject_order: list[str] | None) -> int:
    for slug in subject_order or []:
        if str(slug).startswith("ilk3-"):
            return 3
    return 4


def normalize_subject_order(
    public_ids: list[str], subject_order: list[str] | None = None
) -> list[str]:
    """Kayıtta dersler deneme sırasına dizilir; ders içi seçim sırası korunur."""
    grade = _grade_from_order(subject_order)
    by_id = {
        q.public_id: q
        for q in Question.objects.filter(public_id__in=public_ids).select_related(
            "topic__subject"
        )
    }
    grouped: dict[str, list[str]] = {slug: [] for slug in _slugs_for(grade)}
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
    for slug in _slug_sequence(subject_order, grade):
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
    grade = _grade_from_order(subject_order)
    grouped: dict[str, list[str]] = {slug: [] for slug in _slugs_for(grade)}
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
    for slug in _slug_sequence(subject_order, grade):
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
    grouped: dict[str, list[str]] = {slug: [] for slug in _slugs_for(exam_grade(exam))}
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
    had_items = PrintExamItem.objects.filter(exam=exam).exists()
    count = replace_exam_questions(exam, public_ids)
    carried = dict(exam.answer_key or {}) if had_items else {}
    new_key: dict[str, str] = {}
    for item in PrintExamItem.objects.filter(exam=exam).select_related("question"):
        letter = clean_letter(carried.get(str(item.number))) or (
            item.question.correct_option or ""
        )
        letter = str(letter).strip().upper()
        if letter in OPTION_SET:
            new_key[str(item.number)] = letter
    exam.answer_key = new_key
    exam.save(update_fields=["answer_key", "updated_at"])
    return count
