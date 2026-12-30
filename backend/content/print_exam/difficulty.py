"""İlkokul soru seviyesi ve deneme dağılımı: her derste %30 kolay, %50 orta, %20 zor."""

from __future__ import annotations

import re

from content.models import PrintExamItem, Question

from .mix_profiles import STANDARD, profile_for_exam, profile_percents, profile_text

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


def target_counts(total: int, profile: str = STANDARD) -> dict[str, int]:
    """Soru sayısına göre kolay/orta/zor adetleri. Toplam, soru sayısına eşittir."""
    n = max(0, int(total or 0))
    if n == 0:
        return {EASY: 0, MEDIUM: 0, HARD: 0}
    shares = _SHARES if profile == STANDARD else tuple(
        (level, pct / 100) for level, pct in zip(LEVELS, profile_percents(profile))
    )
    raw = [(level, n * share) for level, share in shares]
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


def _subject_mix(questions: list[Question], subject_name: str, profile: str = STANDARD) -> dict:
    total = len(questions)
    targets = target_counts(total, profile)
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
            f"{subject_name}: {LEVEL_LABEL[level]} fazla ({extra}). "
            f"Şu soruları {want} yapın veya değiştirin: " + "; ".join(names)
        )
    return {
        "ok": ok,
        "name": subject_name,
        "total": total,
        "counts": counts,
        "targets": targets,
        "suggestions": suggestions,
    }


def mix_report(questions: list[Question], profile: str = STANDARD) -> dict:
    """Her dersin kendi soru sayısına göre kolay/orta/zor dağılımı."""
    grouped: dict[str, list[Question]] = {}
    names: dict[str, str] = {}
    order: list[str] = []
    for question in questions:
        subject = question.topic.subject
        slug = subject.slug
        if slug not in grouped:
            grouped[slug] = []
            names[slug] = subject.name
            order.append(slug)
        grouped[slug].append(question)
    subjects = [_subject_mix(grouped[slug], names[slug], profile) for slug in order]
    total = len(questions)
    counts = {level: 0 for level in LEVELS}
    targets = {level: 0 for level in LEVELS}
    suggestions: list[str] = []
    for row in subjects:
        for level in LEVELS:
            counts[level] += row["counts"][level]
            targets[level] += row["targets"][level]
        suggestions.extend(row["suggestions"])
    ok = all(row["ok"] for row in subjects)
    message = ""
    if total and not ok:
        bits = []
        for row in subjects:
            if row["ok"]:
                continue
            want = row["targets"]
            have = row["counts"]
            bits.append(
                f"{row['name']} ({row['total']} soru): "
                f"{want[EASY]} kolay, {want[MEDIUM]} orta, {want[HARD]} zor olmalı; "
                f"şu an {have[EASY]} kolay, {have[MEDIUM]} orta, {have[HARD]} zor."
            )
        message = (
            f"Uyarı: zorluk dağılımı hedefe uymuyor. Her derste dağılım {profile_text(profile)} olmalı. "
            + " ".join(bits)
            + (" " + " ".join(suggestions) if suggestions else "")
        )
    return {
        "ok": ok,
        "total": total,
        "counts": counts,
        "targets": targets,
        "subjects": subjects,
        "message": message,
        "suggestions": suggestions,
        "profile": profile,
    }


def questions_for_ids(public_ids: list[str]) -> list[Question]:
    by_id = {
        question.public_id: question
        for question in Question.objects.filter(public_id__in=public_ids).select_related(
            "topic__subject"
        )
    }
    return [by_id[pid] for pid in public_ids if pid in by_id]


def mix_report_for_ids(public_ids: list[str], profile: str = STANDARD) -> dict:
    return mix_report(questions_for_ids(public_ids), profile)


def mix_report_for_exam(exam) -> dict:
    questions = [
        item.question
        for item in PrintExamItem.objects.filter(exam=exam)
        .select_related("question", "question__topic", "question__topic__subject")
        .order_by("number")
    ]
    return mix_report(questions, profile_for_exam(exam))


def mix_summary(report: dict) -> str:
    rule = (
        "Her derste dağılım, o dersin soru sayısına göre "
        f"{profile_text(report.get('profile'))} olmalı."
    )
    if not report["total"]:
        return rule
    parts = []
    for row in report.get("subjects") or []:
        targets = row["targets"]
        counts = row["counts"]
        parts.append(
            f"{row['name']}: hedef {targets[EASY]} kolay, {targets[MEDIUM]} orta, {targets[HARD]} zor; "
            f"seçili {counts[EASY]} kolay, {counts[MEDIUM]} orta, {counts[HARD]} zor."
        )
    return " ".join(parts) if parts else rule
