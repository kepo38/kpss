"""Cevap anahtarı — ayrı dosya/metin; soruyu çözmez."""

from __future__ import annotations

import re

from PIL import Image

from .constants import MAX_QUESTIONS, OPTION_SET, OPTIONS
from .omr import read_optical_form

_PAIR_RE = re.compile(
    r"(?:^|[^\d])(\d{1,3})\s*[-.:)\t ,;/]*\s*([A-Da-d])\b",
    re.MULTILINE,
)


def parse_answer_key(raw: str, question_count: int = MAX_QUESTIONS) -> dict[str, str]:
    """ABCD…, 1-A 2-B, 1. A, CSV. Tire = boş. Soruyu çözmez."""
    text = (raw or "").strip()
    if not text:
        return {}
    limit = max(1, min(int(question_count or MAX_QUESTIONS), MAX_QUESTIONS))
    pairs = _PAIR_RE.findall(text)
    if pairs:
        out: dict[str, str] = {}
        for num, letter in pairs:
            n = int(num)
            if 1 <= n <= limit:
                out[str(n)] = letter.upper()
        if out:
            return out
    compact = re.sub(r"[^A-Da-d\-]", "", text)
    if not compact:
        return {}
    out = {}
    for i, ch in enumerate(compact[:limit], start=1):
        if ch == "-":
            continue
        out[str(i)] = ch.upper()
    return out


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
    """Anahtarı denemeye yazar; kitapçık sorularındaki doğru şıkkı da hizalar."""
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
        if letter and item.question.correct_option != letter:
            item.question.correct_option = letter
            item.question.save(update_fields=["correct_option"])
    return clean
