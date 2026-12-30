"""Cevap anahtarı metnini okur. Başlık kelimeleri cevap sayılmaz; belirsiz metin reddedilir."""

from __future__ import annotations

import re

from .constants import MAX_QUESTIONS

_LETTERS = "A-Da-d"
_EXPORT_RE = re.compile(rf"^([AB])(\d{{1,6}})([{_LETTERS}\-]+)$")
_PAIR_RE = re.compile(
    rf"(?<![\w])(\d{{1,3}})(?:\s*[-.:)\t ,;/=]+\s*|)([{_LETTERS}\-])(?![\w])"
)
_COMPACT_RE = re.compile(rf"^[{_LETTERS}\-]+$")
_SPLIT_RE = re.compile(r"[\s,;|/]+")


class AnswerKeyError(ValueError):
    pass


def _fold(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("İ", "i").replace("I", "ı").lower()).strip(" :.-\t")


def _compact(chars: str, limit: int, strict: bool) -> dict[str, str]:
    if strict and len(chars) > limit:
        raise AnswerKeyError(f"Anahtarda {len(chars)} cevap var, denemede {limit} soru var.")
    return {str(i): ch.upper() for i, ch in enumerate(chars[:limit], start=1) if ch != "-"}


def _export_rows(lines: list[str], limit: int, strict: bool):
    rows = [_EXPORT_RE.match(line) for line in lines]
    if not rows or not all(rows):
        return None
    by_kind = {m.group(1): m.group(3) for m in rows}
    kind = "A" if "A" in by_kind else "B"
    return _compact(by_kind[kind], limit, strict), kind


def _plain_export(lines: list[str], limit: int):
    """`AABCD…` / `BBACD…`: tür harfi + tam soru sayısı kadar cevap."""
    if not 1 <= len(lines) <= 2:
        return None
    if not all(re.fullmatch(r"[AB][A-D\-]+", ln) and len(ln) == limit + 1 for ln in lines):
        return None
    kinds = [ln[0] for ln in lines]
    if len(set(kinds)) != len(kinds):
        return None
    line = lines[kinds.index("A")] if "A" in kinds else lines[0]
    return _compact(line[1:], limit, True), line[0]


def _group_start(label: str, groups) -> int | None:
    want = _fold(label)
    if not want:
        return None
    for name, numbers in groups or []:
        if numbers and _fold(name) == want:
            return numbers[0] - 1
    return None


def _numbered(lines: list[str], limit: int, groups, strict: bool) -> dict[str, str]:
    out: dict[str, str] = {}
    seen: set[int] = set()
    offset = 0
    for line in lines:
        pairs = list(_PAIR_RE.finditer(line))
        head = line[: pairs[0].start()] if pairs else line
        start = _group_start(head, groups)
        if start is not None:
            offset = start
        for m in pairs:
            n = int(m.group(1)) + offset
            if strict and n in seen:
                raise AnswerKeyError(
                    f"{n}. soru anahtarda birden fazla kez geçiyor. Numaralar her derste 1'den "
                    "başlıyorsa her dersin başına ders adını yazın."
                )
            if strict and not 1 <= n <= limit:
                raise AnswerKeyError(f"Anahtardaki {n}. soru denemede yok ({limit} soru).")
            seen.add(n)
            if 1 <= n <= limit and m.group(2) != "-":
                out[str(n)] = m.group(2).upper()
    return out


def _compact_chars(lines: list[str], groups) -> str:
    chars = []
    for line in lines:
        body = line.split(":", 1)[1] if ":" in line else line
        tokens = [t for t in _SPLIT_RE.split(body.strip()) if t]
        if not tokens:
            continue
        good = [bool(_COMPACT_RE.match(t)) for t in tokens]
        if all(good):
            chars.extend(tokens)
            continue
        # "Matematik ABCD" veya "Matematik A B C D": baştaki ders adını atla.
        first = good.index(True) if True in good else len(tokens)
        label, tail = " ".join(tokens[:first]), tokens[first:]
        if tail and all(good[first:]) and (
            _group_start(label, groups) is not None
            or (len(tail) == 1 and len(tail[0]) >= 3 and tail[0].isupper())
        ):
            chars.extend(tail)
            continue
        if ":" in line or (any(good) and len(tokens) > 1 and sum(good) * 2 >= len(tokens)):
            bad = tokens[good.index(False)]
            raise AnswerKeyError(f"Anahtarda geçersiz değer: «{bad[:20]}». Yalnızca A, B, C, D ve - kullanın.")
        if not any(ch.isalpha() for ch in line) and any(ch.isdigit() for ch in line):
            raise AnswerKeyError(f"Anahtar satırı anlaşılamadı: «{line[:30]}».")
        if len(lines) == 1:
            raise AnswerKeyError("Anahtar anlaşılamadı. ABCD… veya 1-A 2-B biçiminde yazın.")
        typo = any(len(t) >= 3 and sum(c in "ABCD" for c in t) * 10 >= len(t) * 6 for t in tokens)
        if typo or re.search(r"\d", line):
            raise AnswerKeyError(f"Anahtar satırı anlaşılamadı: «{line[:30]}».")
        # Yalnızca başlık satırı (ör. ders adı) atlanır.
    return "".join(chars)


def read_answer_key(raw: str, question_count: int = MAX_QUESTIONS, groups=None, strict=True):
    """(basılı sıraya göre anahtar, kitapçık türü)."""
    text = (raw or "").replace("\ufeff", "").replace('"', "").replace("–", "-").replace("—", "-").strip()
    if not text:
        return {}, "A"
    limit = max(1, min(int(question_count or MAX_QUESTIONS), MAX_QUESTIONS))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    found = _export_rows(lines, limit, strict) or (_plain_export(lines, limit) if strict else None)
    if found:
        return found
    if any(_PAIR_RE.search(ln) for ln in lines):
        return _numbered(lines, limit, groups, strict), "A"
    return _compact(_compact_chars(lines, groups), limit, strict), "A"
