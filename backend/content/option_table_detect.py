"""Tablo / sütunlu şık algılama ve <!--optcols:...--> başlık yardımcıları."""

from __future__ import annotations

import re

from content.models import Question

OPT_COLS_RE = re.compile(r"\s*<!--optcols:([^>]*)-->\s*")
_DASH_SPLIT = re.compile(r"\s+(?:[-–—―−]{1,3}|---+)\s+")
_PIPE_SPLIT = re.compile(r"\s*\|\s*")
_COLON_SPLIT = re.compile(r"\s+:\s+")
_LABELED_SPLIT = re.compile(r"\s*[,;]\s*(?=[^,:]{1,24}:)")
_MARKUP_RE = re.compile(
    r"\{/?(?:green|red|blue|g|r|m)\}|\*\*|__",
    re.IGNORECASE,
)


def _plain(text: str) -> str:
    s = _MARKUP_RE.sub("", str(text or ""))
    return re.sub(r"\s+", " ", s.replace("\u00a0", " ")).strip()


def strip_optcols_marker(stem: str) -> str:
    cleaned = OPT_COLS_RE.sub("\n", str(stem or ""))
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def extract_optcols_marker(stem: str) -> list[str]:
    m = OPT_COLS_RE.search(str(stem or ""))
    if not m:
        return []
    parts = [p.strip()[:32] for p in m.group(1).split("|") if p.strip()]
    return parts if len(parts) in (2, 3) else []


def extract_table_headers(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        label = _plain(str(item or ""))[:32]
        if label:
            out.append(label)
    return out if len(out) in (2, 3) else []


def attach_optcols_marker(stem: str, headers: list[str]) -> str:
    body = strip_optcols_marker(stem)
    clean_headers = [h.strip()[:32] for h in (headers or []) if h and h.strip()]
    if len(clean_headers) not in (2, 3):
        return body
    # Stem içinde aynı başlık satırı (ör. "Cümle | Anlam") varsa tekrarını temizle.
    folded_hdr = "|".join(_plain(h).casefold() for h in clean_headers)
    kept_lines: list[str] = []
    for line in body.splitlines():
        parts = [p.strip() for p in _PIPE_SPLIT.split(_plain(line)) if p.strip()]
        if len(parts) == len(clean_headers) and "|".join(p.casefold() for p in parts) == folded_hdr:
            continue
        words = _plain(line).split()
        if len(words) == len(clean_headers) and "|".join(w.casefold() for w in words) == folded_hdr:
            continue
        kept_lines.append(line)
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(kept_lines)).strip()
    marker = f"<!--optcols:{'|'.join(clean_headers)}-->"
    return f"{body}\n{marker}" if body else marker


def split_option_cells(raw: str) -> list[str] | None:
    text = _plain(raw)
    if not text:
        return None
    if "|" in text:
        parts = [p.strip() for p in _PIPE_SPLIT.split(text) if p.strip()]
        if len(parts) >= 2:
            return parts
    if ":" in text:
        chunks = _LABELED_SPLIT.split(text)
        if len(chunks) >= 2:
            vals: list[str] = []
            ok = True
            for chunk in chunks:
                idx = chunk.find(":")
                if idx < 1:
                    ok = False
                    break
                key = chunk[:idx].strip()
                val = chunk[idx + 1 :].strip()
                if not key or not val or len(key) > 24:
                    ok = False
                    break
                vals.append(val)
            if ok and len(vals) >= 2:
                return vals
        colon_parts = [p.strip() for p in _COLON_SPLIT.split(text) if p.strip()]
        if len(colon_parts) in (2, 3):
            return colon_parts
    parts = [p.strip() for p in _DASH_SPLIT.split(text) if p.strip()]
    return parts if len(parts) >= 2 else None


def _headers_from_stem_pipe_line(stem: str, columns: int) -> list[str]:
    for line in strip_optcols_marker(stem).splitlines():
        if "|" not in line:
            continue
        parts = [p.strip() for p in _PIPE_SPLIT.split(_plain(line)) if p.strip()]
        if len(parts) == columns and all(len(p) <= 28 for p in parts):
            return parts
    return []


def detect_option_table(
    stem: str,
    options: dict[str, str] | None,
    explicit_headers: list[str] | None = None,
) -> tuple[str, str]:
    """OCR sonrası şıkların ikili/üçlü tablo olup olmadığını belirler."""
    opts = options or {}
    filled = [
        (opts.get(letter) or "").strip()
        for letter in "ABCDE"
        if (opts.get(letter) or "").strip()
    ]
    if len(filled) < 3:
        return Question.OPTION_TABLE_NONE, stem

    headers = extract_table_headers(explicit_headers) or extract_optcols_marker(stem)

    if headers:
        col_n = len(headers)
        matched = sum(
            1
            for val in filled
            if (cells := split_option_cells(val)) is not None and len(cells) == col_n
        )
        if matched >= 3:
            mode = (
                Question.OPTION_TABLE_DUAL
                if col_n == 2
                else Question.OPTION_TABLE_TRIPLE
            )
            return mode, attach_optcols_marker(stem, headers)

    # Açık başlık yoksa bile en az 3 şık "|" ile eşit sütuna bölünüyorsa tablo olarak işaretle.
    counts: dict[int, int] = {}
    for val in filled:
        if "|" not in val:
            continue
        parts = [p.strip() for p in _PIPE_SPLIT.split(_plain(val)) if p.strip()]
        if len(parts) in (2, 3):
            counts[len(parts)] = counts.get(len(parts), 0) + 1
    for col_n in (2, 3):
        if counts.get(col_n, 0) >= 3:
            found_headers = headers if len(headers) == col_n else _headers_from_stem_pipe_line(stem, col_n)
            mode = (
                Question.OPTION_TABLE_DUAL
                if col_n == 2
                else Question.OPTION_TABLE_TRIPLE
            )
            updated_stem = (
                attach_optcols_marker(stem, found_headers) if found_headers else stem
            )
            return mode, updated_stem

    return Question.OPTION_TABLE_NONE, stem
