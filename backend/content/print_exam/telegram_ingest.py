"""Telegram «ilkokul» etiketi — soruyu ilkokul havuzuna, çözümle birlikte alır."""

from __future__ import annotations

import re
import uuid

from content.models import Question, Subject, Topic

from .bank import ensure_ilkokul_curriculum
from .difficulty import classify_ilkokul_difficulty
from .pdf_ingest import _fold, infer_ders, match_ilkokul_topic

_TAG = re.compile(r"^#?ilkokul$", re.IGNORECASE)


def _is_ilkokul_token(token: str) -> bool:
    raw = (token or "").strip().lstrip("#")
    folded = raw.casefold().replace("ı", "i").replace("İ", "i")
    return folded == "ilkokul" or bool(_TAG.match((token or "").strip()))


def split_ilkokul_caption(caption: str) -> tuple[bool, str]:
    """Alt yazıdaki ilkokul etiketini ayırır. Kalan metin çözüm olarak kalır."""
    raw = (caption or "").strip()
    if not raw:
        return False, ""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if not lines:
        return False, ""
    first = lines[0]
    first_token = first.split()[0] if first.split() else ""
    if _is_ilkokul_token(first) or _is_ilkokul_token(first_token):
        rest_first = ""
        if not _is_ilkokul_token(first) and first_token:
            rest_first = first[len(first_token) :].strip()
        rest_lines = ([rest_first] if rest_first else []) + lines[1:]
        return True, "\n".join(rest_lines).strip()
    return False, raw


def default_ilkokul_topic() -> Topic | None:
    ensure_ilkokul_curriculum()
    return (
        Topic.objects.filter(
            is_active=True,
            subject__is_active=True,
            subject__content_bank=Subject.BANK_ILKOKUL,
        )
        .select_related("subject")
        .order_by("subject__sort_order", "sort_order", "id")
        .first()
    )


def is_ilkokul_question(question: Question | None) -> bool:
    if question is None:
        return False
    topic = getattr(question, "topic", None)
    subject = getattr(topic, "subject", None) if topic is not None else None
    if subject is None and getattr(question, "topic_id", None):
        question = (
            Question.objects.select_related("topic__subject")
            .filter(pk=question.pk)
            .first()
        )
        subject = getattr(getattr(question, "topic", None), "subject", None)
    return bool(subject and subject.content_bank == Subject.BANK_ILKOKUL)


def _topic_score(blob: str, topic: Topic) -> int:
    name = _fold(topic.name)
    score = 0
    if len(name) >= 4 and name in blob:
        score += 14
    for part in re.split(r"[\s\-_/]+", topic.name or ""):
        token = _fold(part)
        if len(token) >= 4 and token in blob:
            score += 4
    slug = _fold((topic.slug or "").replace("ilk-", "").replace("-", ""))
    if len(slug) >= 4 and slug in blob:
        score += 3
    return score


def classify_ilkokul_topic(
    stem: str,
    options: dict[str, str] | None = None,
    raw_text: str = "",
) -> Topic | None:
    """Ders ve alt konuyu yalnızca ilkokul müfredatından seçer."""
    ensure_ilkokul_curriculum()
    parts = [stem or "", raw_text or ""]
    parts.extend(str(v) for v in (options or {}).values() if v)
    blob_text = "\n".join(parts)
    blob = _fold(blob_text)
    ders = infer_ders(blob_text)
    topics = list(
        Topic.objects.filter(
            is_active=True,
            subject__is_active=True,
            subject__content_bank=Subject.BANK_ILKOKUL,
        ).select_related("subject")
    )
    if not topics:
        return default_ilkokul_topic()
    ranked: list[tuple[Topic, int]] = []
    for topic in topics:
        if ders and _fold(topic.subject.name) != _fold(ders):
            continue
        score = _topic_score(blob, topic)
        if ders:
            score += 8
        if score > 0:
            ranked.append((topic, score))
    if ranked:
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked[0][0]
    return match_ilkokul_topic(ders, "", default_ilkokul_topic(), stem=stem or "")


def place_telegram_question_in_ilkokul(
    question: Question, caption: str = ""
) -> Question:
    """OCR kaydını ilkokul havuzuna taşır: ders, konu, seviye, A–D, ilk_ kimlik."""
    options = {
        "A": question.option_a or "",
        "B": question.option_b or "",
        "C": question.option_c or "",
        "D": question.option_d or "",
    }
    question.difficulty = classify_ilkokul_difficulty(
        question.stem or "", options, caption
    )
    topic = classify_ilkokul_topic(question.stem or "", options)
    if topic is None:
        topic = default_ilkokul_topic()
    if topic is not None:
        question.topic = topic
        if not (question.subtopic or "").strip():
            question.subtopic = topic.name
    question.option_e = ""
    if (question.correct_option or "").upper() == "E":
        question.correct_option = ""
    if not (question.public_id or "").startswith("ilk_"):
        question.public_id = f"ilk_{uuid.uuid4().hex[:10]}"
    from content.option_table_detect import detect_option_table

    if question.option_table == Question.OPTION_TABLE_NONE:
        detected_table, updated_stem = detect_option_table(
            question.stem or "", options
        )
        if detected_table != Question.OPTION_TABLE_NONE:
            question.option_table = detected_table
            question.stem = updated_stem
    question.is_published = False
    question.stem_image_position = Question.STEM_IMAGE_ABOVE
    question.save(
        update_fields=[
            "topic",
            "subtopic",
            "stem",
            "option_e",
            "option_table",
            "correct_option",
            "public_id",
            "is_published",
            "difficulty",
            "stem_image_position",
            "updated_at",
        ]
    )
    return question


def publish_ilkokul_telegram_question(question: Question | None) -> None:
    """Çözüm diyaloğu bitince soruyu ilkokul havuzunda yayınlar."""
    if question is None or not is_ilkokul_question(question):
        return
    if question.is_published:
        return
    question.is_published = True
    question.save(update_fields=["is_published", "updated_at"])


def telegram_panel_destination(question: Question | None) -> str:
    if is_ilkokul_question(question):
        return "Panel → İlkokul → Soru havuzu → çözüm alanında görünür."
    return "Panel → Onay bekleyen sorular → İncele → çözüm alanında görünür."
