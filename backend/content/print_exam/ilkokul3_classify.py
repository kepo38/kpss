"""3. sınıf Telegram sorusunda ders ve konu seçimi."""

from __future__ import annotations

from content.models import Subject, Topic

from .bank import subtopic_hint_entries
from .grade3_bank import ensure_ilkokul3_curriculum
from .ilkokul_classify import _norm, _phrase_hit, _topic_token_score

_SUBJECT_HINTS: dict[str, tuple[tuple[str, int], ...]] = {
    "ilk3-turkce": (
        ("paragraf", 6),
        ("noktalama", 6),
        ("yazim", 5),
        ("deyim", 6),
        ("atasozu", 6),
        ("ana fikir", 6),
        ("5n1k", 6),
        ("siir", 4),
    ),
    "ilk3-matematik": (
        ("toplama", 6),
        ("cikarma", 6),
        ("carpma", 6),
        ("bolme", 6),
        ("kesir", 6),
        ("basamak", 5),
        ("yuvarla", 5),
        ("yuvarlanmis", 6),
        ("onluga", 5),
        ("yuzluge", 5),
        ("dogal sayi", 6),
        ("ritmik", 5),
        ("simetri", 6),
        ("cetele", 6),
    ),
    "ilk3-fen": (
        ("karisim", 6),
        ("fosil", 7),
        ("kayac", 6),
        ("elektrik", 5),
        ("itme", 5),
        ("cekme", 5),
        ("yasam alani", 6),
        ("mikroskobik", 6),
    ),
    "ilk3-hayat": (
        ("trafik", 6),
        ("muhtar", 7),
        ("kaymakam", 7),
        ("belediye", 6),
        ("kroki", 6),
        ("komsuluk", 6),
        ("butce", 5),
        ("cocuk hak", 6),
    ),
    "ilk3-ingilizce": (
        ("hello", 6),
        ("classroom", 6),
        ("family", 5),
        ("breakfast", 6),
        ("english", 5),
        ("how old", 6),
    ),
}


def _weighted_hits(norm: str, hints: tuple[tuple[str, int], ...]) -> int:
    score = 0
    for phrase, weight in hints:
        if _phrase_hit(norm, phrase):
            score += weight
    return score


def classify_ilkokul3_question(
    stem: str,
    options: dict[str, str] | None = None,
    raw_text: str = "",
) -> Topic | None:
    topic, _score = classify_ilkokul3_question_scored(stem, options, raw_text)
    return topic


def classify_ilkokul3_question_scored(
    stem: str,
    options: dict[str, str] | None = None,
    raw_text: str = "",
) -> tuple[Topic | None, int]:
    ensure_ilkokul3_curriculum()
    parts = [stem or "", raw_text or ""]
    for value in (options or {}).values():
        text = str(value or "").strip()
        if text:
            parts.append(text)
    blob = "\n".join(parts)
    norm = _norm(blob)
    topics = list(
        Topic.objects.filter(
            is_active=True,
            subject__is_active=True,
            subject__content_bank=Subject.BANK_ILKOKUL3,
        )
        .select_related("subject")
        .order_by("subject__sort_order", "sort_order", "id")
    )
    if not topics:
        return None, 0

    subject_scores: dict[str, int] = {}
    topic_scores: dict[int, int] = {}
    for topic in topics:
        slug = topic.subject.slug
        score = _topic_token_score(norm, topic)
        for sub_name, _hints in subtopic_hint_entries(topic.slug):
            if _phrase_hit(norm, sub_name):
                score += 8
        topic_scores[topic.id] = score
        subject_scores[slug] = max(subject_scores.get(slug, 0), score)
    for slug, hints in _SUBJECT_HINTS.items():
        subject_scores[slug] = subject_scores.get(slug, 0) + _weighted_hits(norm, hints)

    best_subject = max(subject_scores, key=lambda key: (subject_scores[key], key))
    best_score = subject_scores.get(best_subject, 0)
    if best_score <= 0:
        best_subject = topics[0].subject.slug
        best_score = 0
    pool = [topic for topic in topics if topic.subject.slug == best_subject]
    pool.sort(key=lambda topic: (-topic_scores.get(topic.id, 0), topic.sort_order, topic.id))
    return (pool[0] if pool else None), best_score
