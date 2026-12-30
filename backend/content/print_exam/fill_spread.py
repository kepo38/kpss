"""Paket dışı otomatik doldurma: zorluğu tutturur, konuları yayar, az kullanılanı öne alır."""

from __future__ import annotations

import random
from collections import Counter

from django.db.models import Count

from content.models import PrintExamItem

from .difficulty import LEVELS, MEDIUM, target_counts


def _level(q) -> str:
    return q.difficulty if q.difficulty in LEVELS else MEDIUM


def _sub(q) -> tuple[int, str]:
    return q.topic_id, (q.subtopic or "").strip()


def usage_counts(exam, pool) -> dict[int, int]:
    rows = (
        PrintExamItem.objects.filter(question_id__in=[q.pk for q in pool])
        .exclude(exam_id=exam.pk).values("question_id").annotate(n=Count("id"))
    )
    return {row["question_id"]: row["n"] for row in rows}


def spread_fill(exam, pool: list, chosen: list, target: int, slug: str) -> list:
    """Yeni eklenen soruları konu sırasıyla döndürür."""
    seen = {q.public_id for q in chosen}
    rank_in_pool = {q.pk: i for i, q in enumerate(pool)}
    candidates = [q for q in pool if q.public_id not in seen]
    if not candidates or len(chosen) >= target:
        return []
    used = usage_counts(exam, candidates)
    random.Random(f"{exam.pk}:{slug}").shuffle(candidates)
    want = target_counts(min(target, len(chosen) + len(candidates)))
    have = Counter(_level(q) for q in chosen)
    topics = Counter(q.topic_id for q in chosen)
    subs = Counter(_sub(q) for q in chosen)

    def rank(q):
        need = want[_level(q)] - have[_level(q)]
        return (need > 0, -topics[q.topic_id], -used.get(q.pk, 0), -subs[_sub(q)], need)

    added = []
    while len(chosen) + len(added) < target and candidates:
        q = candidates.pop(max(range(len(candidates)), key=lambda i: rank(candidates[i])))
        added.append(q)
        have[_level(q)] += 1
        topics[q.topic_id] += 1
        subs[_sub(q)] += 1
    return sorted(added, key=lambda q: rank_in_pool[q.pk])
