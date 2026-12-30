"""Öğretmen çözüm sayfası için çözüm görseli ve çizimi."""

from __future__ import annotations

from content.svg_sanitize import sanitize_figure_svg


def solution_media(question) -> dict:
    svg = (question.solution_figure_svg or "").strip()
    return {
        "solution_image": question.solution_image.url if question.solution_image else "",
        "solution_svg": sanitize_figure_svg(svg) if svg else "",
    }
