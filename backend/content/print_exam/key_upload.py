"""Cevap anahtarı dosyası — metin/CSV veya doldurulmuş optik form. Soruyu çözmez."""

from __future__ import annotations

from io import BytesIO

from PIL import Image, UnidentifiedImageError

from content.models import PrintExam

from .answer_key import compact_answer_key, letter_for
from .assemble import ordered_items_for_booklet
from .booklet import subject_groups_for_exam
from .key_parser import AnswerKeyError, read_answer_key
from .omr import read_optical_form
from .pdf_pages import extract_embedded_images, looks_like_pdf
from .print_options import resolved_print_options


def printed_key_text(exam: PrintExam) -> str:
    """Basılı A kitapçığı sırasıyla anahtar."""
    items = ordered_items_for_booklet(exam, "A")
    key = {
        str(n): letter_for(exam, item.number, item.question.correct_option or "")
        for n, item in enumerate(items, start=1)
    }
    return compact_answer_key(key, len(items))


def _to_item_numbers(exam: PrintExam, key: dict[str, str], kind: str) -> dict[str, str]:
    if kind == "B" and not resolved_print_options(exam).get("make_ab_booklets"):
        raise AnswerKeyError("Anahtar B kitapçığına ait ama bu denemede B kitapçığı kapalı.")
    items = ordered_items_for_booklet(exam, kind)
    return {
        str(item.number): key[str(n)]
        for n, item in enumerate(items, start=1)
        if key.get(str(n))
    }


def key_from_text(raw: str, exam: PrintExam) -> dict[str, str]:
    groups = subject_groups_for_exam(exam)
    n = sum(len(numbers) for _name, numbers in groups)
    if not n:
        return {}
    key, kind = read_answer_key(raw, n, groups)
    return _to_item_numbers(exam, key, kind)


def _key_from_image(data: bytes, exam: PrintExam) -> dict[str, str]:
    image = Image.open(BytesIO(data))
    image.load()
    from .scan_ingest import checked_read

    result = checked_read(read_optical_form(
        image, question_count=exam.question_count, groups=subject_groups_for_exam(exam) or None
    ))
    kind = "A"
    if resolved_print_options(exam).get("make_ab_booklets"):
        kind = result.get("booklet_kind") or ""
        if not kind:
            raise AnswerKeyError("Formdaki kitapçık türü okunamadı. A veya B baloncuğu işaretli olmalı.")
    return _to_item_numbers(exam, result.get("answers") or {}, kind)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1254", errors="ignore")


def key_from_bytes(data: bytes, filename: str, exam: PrintExam) -> dict[str, str]:
    name = (filename or "").lower()
    if looks_like_pdf(data) or name.endswith(".pdf"):
        pages = extract_embedded_images(data)
        if pages:
            return _key_from_image(pages[0][1], exam)
        raise AnswerKeyError("PDF içinde optik form görseli bulunamadı.")
    if name.endswith((".txt", ".csv")):
        return key_from_text(_decode(data), exam)
    try:
        return _key_from_image(data, exam)
    except (OSError, UnidentifiedImageError):
        return key_from_text(_decode(data), exam)
