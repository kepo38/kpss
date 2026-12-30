"""Cevap anahtarı — ayrı dosya/metin; soruyu çözmez."""

from __future__ import annotations

from PIL import Image

from .constants import MAX_QUESTIONS, OPTION_SET, OPTIONS
from .key_parser import AnswerKeyError, read_answer_key
from .omr import read_optical_form


def parse_answer_key(raw: str, question_count: int = MAX_QUESTIONS) -> dict[str, str]:
    """ABCD…, 1-A 2-B, 1. A, CSV. Tire = boş. Soruyu çözmez."""
    try:
        return read_answer_key(raw, question_count, strict=False)[0]
    except AnswerKeyError:
        return {}


def compact_answer_key(key: dict | None, question_count: int) -> str:
    n = max(0, int(question_count or 0))
    if n < 1:
        n = max((int(k) for k in (key or {}) if str(k).isdigit()), default=0)
    if n < 1:
        return ""
    data = key or {}
    chars: list[str] = []
    for i in range(1, n + 1):
        raw = data.get(str(i), data.get(i, ""))
        letter = str(raw or "").strip().upper()
        chars.append(letter if letter in OPTION_SET else "-")
    return "".join(chars)


def key_from_optical_image(
    image: Image.Image,
    *,
    question_count: int,
    groups: list[tuple[str, list[int]]] | None = None,
) -> dict[str, str]:
    result = read_optical_form(
        image,
        question_count=question_count,
        groups=groups,
    )
    return result.get("answers") or {}


def letter_for(exam, number: int, fallback: str = "") -> str:
    """Kaynak: deneme cevap anahtarı; yoksa sorudaki doğru şık. Model çözümü yok."""
    stored = (getattr(exam, "answer_key", None) or {}).get(str(number), "")
    letter = str(stored).strip().upper()
    if letter in OPTION_SET:
        return letter
    fb = (fallback or "").strip().upper()
    return fb if fb in OPTION_SET else ""


def apply_answer_key(exam, key: dict[str, str]) -> dict[str, str]:
    """Anahtarı denemeye yazar; havuzda yalnızca cevabı boş soruları doldurur."""
    clean = {
        str(n): letter
        for n, letter in (key or {}).items()
        if str(n).isdigit() and str(letter).strip().upper() in OPTION_SET
    }
    exam.answer_key = clean
    exam.save(update_fields=["answer_key", "updated_at"])
    items = exam.items.select_related("question")
    for item in items:
        letter = clean.get(str(item.number), "")
        if letter and (item.question.correct_option or "").strip().upper() not in OPTION_SET:
            item.question.correct_option = letter
            item.question.save(update_fields=["correct_option"])
    return clean
