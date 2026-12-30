"""3. sınıf Telegram sorusunda ders ve konu seçimi."""

from __future__ import annotations

from content.models import Subject, Topic

from .bank import subtopic_hint_entries
from .grade3_bank import ensure_ilkokul3_curriculum
from .ilkokul3_hints import fallback_topic, math_bonus, obvious_subject, topic_hint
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
    # Dönen puan 3/4. sınıf karşılaştırmasında kullanılır; aşağıdaki ipuçları onu değiştirmez.
    best_score = max(0, subject_scores.get(best_subject, 0))

    text = "\n".join(p for p in (stem, raw_text) if p)
    option_texts = [str(v).strip() for v in (options or {}).values() if str(v or "").strip()]
    ranked: dict[str, int] = {}
    for topic in topics:
        slug = topic.subject.slug
        topic_scores[topic.id] += topic_hint(topic.slug, norm)
        ranked[slug] = max(ranked.get(slug, 0), topic_scores[topic.id])
    for slug, hints in _SUBJECT_HINTS.items():
        if slug in ranked:
            ranked[slug] += _weighted_hits(norm, hints)
    if "ilk3-matematik" in ranked:
        ranked["ilk3-matematik"] += math_bonus(text, option_texts)

    chosen = obvious_subject(text, blob)
    if chosen not in ranked:
        chosen = max(ranked, key=lambda key: ranked[key])
        if ranked[chosen] < 4:
            chosen = topics[0].subject.slug
    pool = [topic for topic in topics if topic.subject.slug == chosen]
    pool.sort(key=lambda topic: (-topic_scores.get(topic.id, 0), topic.sort_order, topic.id))
    if not pool:
        return None, best_score
    if topic_scores[pool[0].id] <= 0:
        fallback = fallback_topic(chosen, text or blob)
        for topic in pool:
            if topic.slug == fallback:
                return topic, best_score
    return pool[0], best_score
