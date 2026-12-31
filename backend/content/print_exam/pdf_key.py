"""PDF sonundaki cevap anahtarını okur; İPTAL soruyu işaretler."""

from __future__ import annotations

import re

from .pdf_chunks import pdf_page_texts

_SUBJECTS = (
    ("turkce", "Türkçe"),
    ("sosyal", "Sosyal Bilgiler"),
    ("hayat", "Hayat Bilgisi"),
    ("din", "Din Kültürü"),
    ("matematik", "Matematik"),
    ("fen", "Fen Bilimleri"),
    ("ingilizce", "İngilizce"),
)
_TOKEN = re.compile(r"İPTAL|IPTAL|[A-D]", re.IGNORECASE)


def _fold(text: str) -> str:
    table = str.maketrans("çğıöşüâîû", "cgiosuaiu")
    return (text or "").replace("İ", "i").replace("I", "i").lower().translate(table)


def _subject_of(line: str) -> str:
    folded = _fold(line)
    for needle, name in _SUBJECTS:
        if needle in folded:
            return name
    return ""


def _letter(piece: str) -> str:
    up = (piece or "").upper().replace("İ", "I")
    if up in {"IPTAL", "A", "B", "C", "D"}:
        return "IPTAL" if up == "IPTAL" else up
    return ""


def _parse_row_key(lines: list[str]) -> dict[str, dict[int, str]]:
    """Üstte soru numaraları, altta ders satırı ve harfler."""
    start = -1
    for i, line in enumerate(lines):
        if line == "1" or line.startswith("1 "):
            start = i
            break
    if start < 0:
        return {}
    numbers: list[int] = []
    i = start
    while i < len(lines) and re.fullmatch(r"\d{1,2}", lines[i]):
        numbers.append(int(lines[i]))
        i += 1
    if len(numbers) < 2:
        joined = lines[start].split()
        if len(joined) >= 2 and all(re.fullmatch(r"\d{1,2}", p) for p in joined):
            numbers = [int(p) for p in joined]
            i = start + 1
        else:
            return {}
    key: dict[str, dict[int, str]] = {}
    current = ""
    letters: list[str] = []

    def flush() -> None:
        nonlocal letters
        if current and letters:
            key[current] = {
                numbers[n]: letters[n]
                for n in range(min(len(numbers), len(letters)))
            }
        letters = []

    while i < len(lines):
        line = lines[i]
        name = _subject_of(line)
        if name:
            flush()
            current = name
            for piece in re.split(r"\s+", line):
                letter = _letter(piece)
                if letter:
                    letters.append(letter)
            i += 1
            continue
        if current and _fold(line) in {"bilgisi", "ahlak bilgisi", "ve ahlak bilgisi"}:
            i += 1
            continue
        parts = [_letter(piece) for piece in re.split(r"\s+", line)]
        if current and parts and all(parts):
            letters.extend(parts)
        i += 1
    flush()
    return key if sum(len(v) for v in key.values()) >= 4 else {}


def parse_answer_key_text(text: str) -> dict[str, dict[int, str]]:
    """A kitapçığı anahtarı: ders → soru no → A–D veya IPTAL."""
    raw = text or ""
    cut = re.search(r"B\s*kitap", raw, re.IGNORECASE)
    if cut:
        raw = raw[: cut.start()]
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    row_key = _parse_row_key(lines)
    if row_key:
        return row_key
    subjects: list[str] = []
    for line in lines:
        name = _subject_of(line)
        if name and name not in subjects and not _TOKEN.fullmatch(line.replace(" ", "")):
            subjects.append(name)
        if len(subjects) >= 2 and line[:1].isdigit():
            break
    if len(subjects) < 2:
        return {}
    tokens: list[str] = []
    started = False
    for line in lines:
        if not started:
            if line == "1" or line.startswith("1 "):
                started = True
            else:
                continue
        if _subject_of(line) and not line[:1].isdigit():
            continue
        if re.fullmatch(r"\d{1,2}", line):
            tokens.append("#" + line)
            continue
        for piece in re.split(r"\s+", line):
            up = piece.upper().replace("İ", "I")
            if up in {"IPTAL", "A", "B", "C", "D"}:
                tokens.append("IPTAL" if up == "IPTAL" else up)
    key: dict[str, dict[int, str]] = {name: {} for name in subjects}
    i = 0
    while i < len(tokens):
        if not tokens[i].startswith("#"):
            i += 1
            continue
        number = int(tokens[i][1:])
        answers = tokens[i + 1 : i + 1 + len(subjects)]
        if len(answers) < len(subjects) or any(a.startswith("#") for a in answers):
            break
        for name, letter in zip(subjects, answers):
            key[name][number] = letter
        i += 1 + len(subjects)
    return key if any(key.values()) else {}


def read_pdf_answer_key(data: bytes) -> tuple[dict[str, dict[int, str]], str]:
    texts = pdf_page_texts(data)
    key_pages = [t for t in texts if "anahtar" in _fold(t)]
    blob = "\n".join(key_pages or texts[-1:])
    key = parse_answer_key_text(blob)
    note = ""
    if key and re.search(r"B\s*kitap", blob, re.IGNORECASE):
        note = "Cevap anahtarında A kitapçığı kullanıldı."
    return key, note


def apply_pdf_answer_key(rows: list[dict], key: dict[str, dict[int, str]]) -> tuple[list[dict], list[str]]:
    if not key:
        return rows, ["Cevap anahtarı okunamadı; doğru şık anahtardan yazılmadı."]
    kept: list[dict] = []
    skipped = 0
    matched = 0
    counters: dict[str, int] = {}
    for row in rows:
        ders = str(row.get("ders") or "")
        counters[ders] = counters.get(ders, 0) + 1
        number = row.get("soru_no")
        if not isinstance(number, int) or number <= 0:
            number = counters[ders]
        subject_key = key.get(ders) or {}
        if not subject_key:
            for name, mapping in key.items():
                if _fold(name)[:4] == _fold(ders)[:4]:
                    subject_key = mapping
                    break
        letter = subject_key.get(number, "")
        if letter == "IPTAL":
            skipped += 1
            continue
        if letter in {"A", "B", "C", "D"}:
            row["dogru"] = letter
            matched += 1
        kept.append(row)
    warnings = []
    if matched:
        warnings.append(f"Cevap anahtarından {matched} sorunun doğru şıkkı yazıldı.")
    if skipped:
        warnings.append(f"{skipped} İPTAL soru alınmadı.")
    return kept, warnings
