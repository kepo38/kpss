"""Soru formu hata verince yazılanları kaydetmeden formda tutar."""

from __future__ import annotations

import copy

from content.models import Question, Topic


def keep_draft(request, question, topic, apply_post) -> Question:
    """Gönderilen alanlarla doldurulmuş, kaydedilmeyen kopya."""
    draft = copy.copy(question) if question is not None else Question()
    apply_post(request, draft, topic or Topic(slug="", name=""), with_files=False)
    draft.subtopic = (request.POST.get("subtopic") or "").strip()[:160]
    return draft
