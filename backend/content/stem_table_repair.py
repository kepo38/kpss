"""Soru gövdesindeki OCR tablo bozulmalarını tespit ve Gemini/Tesseract birleştirme."""

from __future__ import annotations

import re

_TABLE_MARKDOWN_RE = re.compile(r"\|.{0,200}\|")
_TABLE_SEP_RE = re.compile(r"\|\s*[-:]+\s*\|")


def stem_has_markdown_table(stem: str) -> bool:
    s = (stem or "").strip()
    return bool(s and _TABLE_MARKDOWN_RE.search(s) and _TABLE_SEP_RE.search(s))


def stem_needs_table_repair(stem: str) -> bool:
    s = (stem or "").strip()
    if not s or stem_has_markdown_table(s):
        return False
    low = s.lower()
    if any(
        m in low
        for m in (
            "besin içerik",
            "besinlerin görev",
            "görevi",
            "eşleştirmiştir",
            "eşleştirme tablo",
        )
    ):
        return True
    if re.search(r"(?mi)^\*\*[^*]+\s+görevi\*\*", s):
        return True
    if re.search(
        r"(?m)^(Proteinler|Vitaminler|Karbonhidratlar|Mineraller)\s+",
        s,
    ):
        return "|" not in s
    return False


def prefer_stem_after_fallback(tesseract_stem: str, gemini_stem: str) -> str:
    t = (tesseract_stem or "").strip()
    g = (gemini_stem or "").strip()
    if not g:
        return t
    if stem_has_markdown_table(g):
        return g
    if stem_needs_table_repair(t) and not stem_needs_table_repair(g):
        return g
    if "|" in g and "|" not in t:
        return g
    return t