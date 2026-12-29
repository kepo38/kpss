"""Konu analizli karne — D/Y/B/Net, kazanım etiketi, çözüm yönü."""

from __future__ import annotations

import re

from content.models import PrintExam, PrintExamItem, Question

from .answer_key import letter_for
from .constants import OPTION_SET, OPTIONS
from .omr_form import subject_sort_key

# 4. sınıf deneme: 3 yanlış 1 doğruyu götürür.
NET_WRONG_PER_CORRECT = 3
_STATUS_GOOD = "Pekiştirildi"
_STATUS_REVIEW = "Pekiştirilmeli"
_STATUS_RETRY = "Tekrar Edilmeli"
_URL_RE = re.compile(r"https?://[^\s<>\"']+")


def _net(correct: int, wrong: int) -> float:
    return round(max(0.0, correct - wrong / NET_WRONG_PER_CORRECT), 2)


def topic_status(percent: float) -> str:
    if percent >= 80:
        return _STATUS_GOOD
    if percent >= 50:
        return _STATUS_REVIEW
    return _STATUS_RETRY


def solution_media_urls(text: str) -> list[str]:
    return _URL_RE.findall(text or "")[:6]


def grade_print_exam(
    exam: PrintExam, answers: dict[str, str], booklet_kind: str = "A"
) -> dict:
    from .assemble import ordered_items_for_booklet, subject_order_for_exam

    items = ordered_items_for_booklet(exam, booklet_kind)
    by_subject: dict[str, dict] = {}
    by_topic: dict[str, dict] = {}
    questions: list[dict] = []
    correct = wrong = blank = 0

    def bucket(store: dict, key: str, name: str, **extra) -> dict:
        row = store.get(key)
        if row is None:
            row = {
                "key": key,
                "name": name,
                "correct": 0,
                "wrong": 0,
                "blank": 0,
                "total": 0,
                "wrong_numbers": [],
                **extra,
            }
            store[key] = row
        return row

    for print_no, item in enumerate(items, start=1):
        q: Question = item.question
        given = (answers.get(str(print_no)) or "").strip().upper()
        if given not in OPTION_SET:
            given = ""
        key = letter_for(exam, item.number, q.correct_option or "")
        if not given:
            outcome = "blank"
            blank += 1
        elif given == key:
            outcome = "correct"
            correct += 1
        else:
            outcome = "wrong"
            wrong += 1
        subject = q.topic.subject
        topic = q.topic
        s_row = bucket(by_subject, subject.slug, subject.name, slug=subject.slug)
        topic_label = q.subtopic.strip() or topic.name
        t_row = bucket(
            by_topic,
            f"{topic.slug}:{topic_label}",
            topic_label,
            subject=subject.name,
            subject_slug=subject.slug,
            unit=topic.name,
        )
        s_row["total"] += 1
        t_row["total"] += 1
        s_row[outcome] += 1
        t_row[outcome] += 1
        has_solution = bool(
            (q.solution or "").strip()
            or q.solution_image
            or (q.solution_figure_svg or "").strip()
        )
        media = solution_media_urls(q.solution or "")
        if outcome in {"wrong", "blank"}:
            s_row["wrong_numbers"].append(print_no)
            t_row["wrong_numbers"].append(print_no)
        questions.append(
            {
                "number": print_no,
                "item_number": item.number,
                "public_id": q.public_id,
                "subject": subject.name,
                "unit": topic.name,
                "topic": topic_label,
                "subtopic": q.subtopic or "",
                "given": given,
                "correct": key,
                "outcome": outcome,
                "has_solution": has_solution or bool(media),
                "media_urls": media,
            }
        )

    def finish(row: dict) -> dict:
        total = row["total"] or 1
        row["percent"] = round(100.0 * row["correct"] / total, 1)
        row["net"] = _net(row["correct"], row["wrong"])
        row["status"] = topic_status(row["percent"])
        return row

    order = {
        slug: i for i, slug in enumerate(subject_order_for_exam(exam))
    }
    subjects = sorted(
        (finish(v) for v in by_subject.values()),
        key=lambda r: (
            order.get(r.get("slug") or "", 99),
            subject_sort_key(r.get("slug") or r["key"], r["name"]),
        ),
    )
    topics = sorted((finish(v) for v in by_topic.values()), key=lambda r: r["percent"])
    weak = [t for t in topics if t["status"] != _STATUS_GOOD]
    total = len(items)
    return {
        "correct": correct,
        "wrong": wrong,
        "blank": blank,
        "total": total,
        "net": _net(correct, wrong),
        "percent": round(100.0 * correct / total, 1) if total else 0.0,
        "subjects": subjects,
        "topics": topics,
        "weak_topics": weak,
        "questions": questions,
        "booklet_kind": "B" if (booklet_kind or "A").upper() == "B" else "A",
    }
