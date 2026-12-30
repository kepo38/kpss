"""Paket fasikülünde hafta kilidi. Paket dışı denemeler etkilenmez."""

from __future__ import annotations

from content.models import Question

from .curriculum_weeks import question_span, span_allowed, week_label

PACKAGE_KEY = "package"


def package_of(exam) -> dict | None:
    stored = getattr(exam, "print_options", None)
    package = stored.get(PACKAGE_KEY) if isinstance(stored, dict) else None
    return package if isinstance(package, dict) and package.get("product_type") else None


def allowed_by(package: dict | None, question) -> bool:
    if not package:
        return True
    return span_allowed(
        question_span(question),
        int(package.get("week_limit_start") or 1),
        int(package.get("week_limit_end") or 36),
    )


def question_allowed(exam, question) -> bool:
    return allowed_by(package_of(exam), question)


def filter_questions(exam, questions):
    package = package_of(exam)
    if not package:
        return list(questions)
    return [q for q in questions if allowed_by(package, q)]


def split_ids(exam, public_ids: list[str]) -> tuple[list[str], list[str]]:
    """(açık, kilitli) kimlikler. Bilinmeyen kimlikler açık listede kalır."""
    package = package_of(exam)
    if not package or not public_ids:
        return list(public_ids), []
    locked = {
        q.public_id
        for q in Question.objects.filter(public_id__in=public_ids).select_related("topic")
        if not allowed_by(package, q)
    }
    return (
        [pid for pid in public_ids if pid not in locked],
        [pid for pid in public_ids if pid in locked],
    )


def lock_message(exam, locked_count: int) -> str:
    package = package_of(exam) or {}
    scope = week_label(
        int(package.get("week_limit_start") or 1), int(package.get("week_limit_end") or 36)
    )
    return f"{locked_count} soru {scope} kapsamı dışında kaldığı için kitapçığa alınmadı."
