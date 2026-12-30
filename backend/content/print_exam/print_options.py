"""Kitapçık çıktı seçenekleri — öğrenci sayfasına cevap basılmaz."""

from __future__ import annotations

from typing import Any

DEFAULT_PRINT_OPTIONS = {
    "include_front_cover": True,
    "include_back_cover": True,
    "include_optical": True,
    "include_optical_logo": True,
    "include_answer_key": False,
    "include_solutions": False,
    "booklet_kind": "A",
    "make_ab_booklets": False,
    "include_watermark": True,
    "auto_pack": True,
}


def resolved_print_options(exam) -> dict[str, Any]:
    stored = getattr(exam, "print_options", None) if exam is not None else None
    if not isinstance(stored, dict):
        stored = {}
    out = dict(DEFAULT_PRINT_OPTIONS)
    for key, default in DEFAULT_PRINT_OPTIONS.items():
        if key == "booklet_kind":
            kind = str(stored.get(key) or default).strip().upper()
            out[key] = "B" if kind == "B" else "A"
        elif key in stored:
            out[key] = bool(stored.get(key))
        else:
            out[key] = default
    if "make_ab_booklets" not in stored and out.get("booklet_kind") == "B":
        out["make_ab_booklets"] = True
    from .assemble import exam_grade, included_subjects_for_exam, normalize_subject_slugs

    out["subject_order"] = normalize_subject_slugs(stored.get("subject_order"), exam_grade(exam))
    out["included_subjects"] = included_subjects_for_exam(exam)
    return out


def print_options_from_post(post, grade: int = 4) -> dict[str, Any]:
    from .assemble import normalize_subject_slugs

    kind = (post.get("booklet_kind") or "A").strip().upper()
    return {
        "include_front_cover": post.get("include_front_cover") == "1",
        "include_back_cover": post.get("include_back_cover") == "1",
        "include_optical": post.get("include_optical") == "1",
        "include_optical_logo": post.get("include_optical_logo") == "1",
        "include_answer_key": post.get("include_answer_key") == "1",
        "include_solutions": post.get("include_solutions") == "1",
        "booklet_kind": "A",
        "make_ab_booklets": post.get("make_ab_booklets") == "1" or kind == "B",
        "auto_pack": post.get("auto_pack") == "1",
        "subject_order": normalize_subject_slugs(post.get("subject_order"), grade),
    }
