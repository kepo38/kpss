"""İlkokul soru seviyesi ve deneme dağılımı: %30 kolay, %50 orta, %20 zor."""

from __future__ import annotations

import re

from content.models import PrintExamItem, Question

EASY = Question.DIFFICULTY_EASY
MEDIUM = Question.DIFFICULTY_MEDIUM
HARD = Question.DIFFICULTY_HARD
LEVELS = (EASY, MEDIUM, HARD)
LEVEL_LABEL = {
    EASY: "Kolay",
    MEDIUM: "Orta",
    HARD: "Zor",
}
_SHARES = ((EASY, 0.30), (MEDIUM, 0.50), (HARD, 0.20))
_CAPTION_LEVEL = {
    "kolay": EASY,
    "orta": MEDIUM,
    "zor": HARD,
}
_HARD_MARKS = (
    "buna göre",
    "buna gore",
    "aşağıdaki bilgilere",
    "asagidaki bilgilere",
    "kaç farklı",
    "kac farkli",
    "önce",
    "once",
    "hem ",
)
_EASY_MARKS = ("nedir", "hangisidir", "kaçtır", "kactir")


def target_counts(total: int) -> dict[str, int]:
    """Soru sayısına göre kolay/orta/zor adetleri. Toplam, soru sayısına eşittir."""
    n = max(0, int(total or 0))
    if n == 0:
        return {EASY: 0, MEDIUM: 0, HARD: 0}
    raw = [(level, n * share) for level, share in _SHARES]
    counts = {level: int(value) for level, value in raw}
    remain = n - sum(counts.values())
    order = sorted(
        raw,
        key=lambda item: (item[1] - int(item[1]), item[0] == MEDIUM, item[0] == EASY),
        reverse=True,
    )
    for level, _value in order:
        if remain <= 0:
            break
        counts[level] += 1
        remain -= 1
    return counts


def _fold(text: str) -> str:
    return (text or "").casefold().replace("ı", "i").replace("İ", "i")


def caption_difficulty(caption: str) -> str:
    for token in re.split(r"\s+", caption or ""):
        key = _fold(token.strip(".,;:#!"))
        if key in _CAPTION_LEVEL:
            return _CAPTION_LEVEL[key]
    return ""


def classify_ilkokul_difficulty(
    stem: str,
    options: dict[str, str] | None = None,
    caption: str = "",
) -> str:
    """Telegram ve PDF sorusuna seviye verir. Alt yazıdaki kolay/orta/zor önceliklidir."""
    tagged = caption_difficulty(caption)
    if tagged:
        return tagged
    blob = " ".join(
        [stem or "", *[str(value) for value in (options or {}).values() if value]]
    )
    folded = _fold(blob)
    words = [part for part in re.split(r"\s+", blob.strip()) if part]
    sentences = len([part for part in re.split(r"[.!?]+", stem or "") if part.strip()])
    score = 0
    if len(words) <= 14 and sentences <= 1:
        score -= 2
    elif len(words) >= 36 or sentences >= 3:
        score += 2
    if any(mark in folded for mark in _HARD_MARKS):
        score += 2
    if any(mark in folded for mark in _EASY_MARKS) and len(words) <= 18:
        score -= 1
    if score <= -1:
        return EASY
    if score >= 2:
        return HARD
    return MEDIUM


def _level_of(question: Question) -> str:
    level = (question.difficulty or "").strip()
    return level if level in LEVELS else MEDIUM


def mix_report(questions: list[Question]) -> dict:
    total = len(questions)
    targets = target_counts(total)
    counts = {level: 0 for level in LEVELS}
    grouped: dict[str, list[Question]] = {level: [] for level in LEVELS}
    for question in questions:
        level = _level_of(question)
        counts[level] += 1
        grouped[level].append(question)
    ok = total == 0 or counts == targets
    surplus = [level for level in LEVELS if counts[level] > targets[level]]
    missing = [level for level in LEVELS if counts[level] < targets[level]]
    suggestions: list[str] = []
    for level in surplus:
        extra = counts[level] - targets[level]
        names = []
        for question in grouped[level][:extra]:
            stem = " ".join((question.stem or "").split())
            if len(stem) > 70:
                stem = stem[:67] + "..."
            names.append(f"{question.public_id} ({stem})")
        want = ", ".join(LEVEL_LABEL[item] for item in missing) or "diğer seviye"
        suggestions.append(
            f"{LEVEL_LABEL[level]} fazla ({extra}). Şu soruları {want} yapın veya değiştirin: "
            + "; ".join(names)
        )
    message = ""
    if total and not ok:
        message = (
            f"Deneme kaydedilmedi. {total} soru için dağılım %30 kolay, %50 orta, %20 zor olmalı: "
            f"{targets[EASY]} kolay, {targets[MEDIUM]} orta, {targets[HARD]} zor. "
            f"Şu an {counts[EASY]} kolay, {counts[MEDIUM]} orta, {counts[HARD]} zor. "
            + " ".join(suggestions)
        )
    return {
        "ok": ok,
        "total": total,
        "counts": counts,
        "targets": targets,
        "message": message,
        "suggestions": suggestions,
    }


def questions_for_ids(public_ids: list[str]) -> list[Question]:
    by_id = {
        question.public_id: question
        for question in Question.objects.filter(public_id__in=public_ids)
    }
    return [by_id[pid] for pid in public_ids if pid in by_id]


def mix_report_for_ids(public_ids: list[str]) -> dict:
    return mix_report(questions_for_ids(public_ids))


def mix_report_for_exam(exam) -> dict:
    questions = [
        item.question
        for item in PrintExamItem.objects.filter(exam=exam)
        .select_related("question")
        .order_by("number")
    ]
    return mix_report(questions)


def mix_summary(report: dict) -> str:
    if not report["total"]:
        return "Soru eklenince dağılım %30 kolay, %50 orta, %20 zor olmalı."
    targets = report["targets"]
    counts = report["counts"]
    return (
        f"Hedef: {targets[EASY]} kolay, {targets[MEDIUM]} orta, {targets[HARD]} zor. "
        f"Seçili: {counts[EASY]} kolay, {counts[MEDIUM]} orta, {counts[HARD]} zor."
    )
