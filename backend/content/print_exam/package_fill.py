"""Paket fasikülü için soru seçimi: hafta kilidi, sarmal oran, zorluk ve konu çeşitliliği."""

from __future__ import annotations

import random
from collections import Counter

from .curriculum_weeks import in_range, question_span, span_allowed
from .difficulty import LEVELS, MEDIUM, target_counts
from .mix_profiles import normalize_profile

NEW = "new"
REVIEW = "review"


def _level(question) -> str:
    return question.difficulty if question.difficulty in LEVELS else MEDIUM


def _buckets(package: dict, span) -> frozenset[str]:
    new_start = package.get("new_week_start")
    if not new_start or span is None:
        return frozenset()
    end = int(package["week_limit_end"])
    out = set()
    if in_range(span, new_start, end):
        out.add(NEW)
    if span[0] < new_start:
        out.add(REVIEW)
    return frozenset(out)


def new_quota(package: dict, total: int) -> int:
    share = int(package.get("new_share") or 0)
    return int(total * share / 100 + 0.5)


def _topic_key(question) -> tuple[str, str]:
    return question.topic.slug, (question.subtopic or "")


def pick_subject(
    package: dict,
    pool: list,
    target: int,
    *,
    chosen: list | None = None,
    avoid: set[str] | frozenset = frozenset(),
    seed: str = "",
) -> list:
    """Mevcut seçimi korur ve hedefe tamamlar. Kilitli sorular alınmaz."""
    start = int(package.get("week_limit_start") or 1)
    end = int(package.get("week_limit_end") or 36)
    picked = list(chosen or [])
    seen = {q.public_id for q in picked}
    candidates = []
    for q in pool:
        if q.public_id in seen:
            continue
        span = question_span(q)
        if span_allowed(span, start, end):
            candidates.append((q, _buckets(package, span)))
    random.Random(seed).shuffle(candidates)

    size = max(len(picked), min(target, len(picked) + len(candidates)))
    want = target_counts(size, normalize_profile(package.get("difficulty_profile")))
    want_new = new_quota(package, size)
    want_bucket = {NEW: want_new, REVIEW: size - want_new}
    have_level: Counter = Counter()
    have_bucket: Counter = Counter()
    have_topic: Counter = Counter()
    have_sub: Counter = Counter()

    def take(q, bucket):
        have_level[_level(q)] += 1
        if bucket:
            have_bucket[bucket] += 1
        key = _topic_key(q)
        have_topic[key[0]] += 1
        have_sub[key] += 1

    def best_bucket(buckets):
        if not buckets:
            return ""
        return max(sorted(buckets), key=lambda b: want_bucket[b] - have_bucket[b])

    for q in picked:
        take(q, best_bucket(_buckets(package, question_span(q))))

    while len(picked) < size and candidates:
        def rank(item):
            q, buckets = item
            level = _level(q)
            bucket = best_bucket(buckets)
            bucket_need = want_bucket[bucket] - have_bucket[bucket] if bucket else 0
            key = _topic_key(q)
            return (
                want[level] - have_level[level] > 0,
                q.public_id not in avoid,
                bucket_need > 0,
                -have_sub[key],
                -have_topic[key[0]],
                bucket_need,
                want[level] - have_level[level],
            )

        index = max(range(len(candidates)), key=lambda i: rank(candidates[i]))
        q, buckets = candidates.pop(index)
        take(q, best_bucket(buckets))
        picked.append(q)
    return picked


def fill_for_exam(exam, package: dict, pool: list, chosen: list, target: int, slug: str) -> list:
    """Deneme formundaki otomatik doldurma."""
    avoid: set[str] = set()
    if package.get("allow_reuse"):
        from .package_build import sibling_question_ids

        avoid = sibling_question_ids(exam)
    return pick_subject(
        package, pool, target, chosen=chosen, avoid=avoid, seed=f"{exam.pk}:{slug}"
    )


def trim_for_package(package: dict, questions: list, target: int) -> list[str]:
    want = target_counts(target, normalize_profile(package.get("difficulty_profile")))
    kept, rest = [], []
    have: Counter = Counter()
    for q in questions:
        level = _level(q)
        if have[level] < want[level]:
            have[level] += 1
            kept.append(q.public_id)
        else:
            rest.append(q.public_id)
    return (kept + rest)[: max(0, target)]
