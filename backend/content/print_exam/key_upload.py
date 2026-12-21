"""Cevap anahtarı dosyası — metin/CSV veya doldurulmuş optik form. Soruyu çözmez."""

from __future__ import annotations

from io import BytesIO

from PIL import Image, UnidentifiedImageError

from content.models import PrintExam

from .answer_key import key_from_optical_image, parse_answer_key
from .booklet import subject_groups_for_exam
from .pdf_pages import extract_embedded_images, looks_like_pdf


def key_from_bytes(data: bytes, filename: str, exam: PrintExam) -> dict[str, str]:
    name = (filename or "").lower()
    n = exam.question_count
    groups = subject_groups_for_exam(exam) or None
    if looks_like_pdf(data) or name.endswith(".pdf"):
        pages = extract_embedded_images(data)
        if pages:
            image = Image.open(BytesIO(pages[0][1]))
            image.load()
            return key_from_optical_image(image, question_count=n, groups=groups)
        return parse_answer_key(data.decode("utf-8", errors="ignore"), n)
    if name.endswith((".txt", ".csv")):
        return parse_answer_key(data.decode("utf-8", errors="ignore"), n)
    try:
        image = Image.open(BytesIO(data))
        image.load()
    except (OSError, UnidentifiedImageError):
        return parse_answer_key(data.decode("utf-8", errors="ignore"), n)
    return key_from_optical_image(image, question_count=n, groups=groups)
