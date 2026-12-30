"""Optik form kaydı — veli tekli ve panel toplu okuma ortak."""

from __future__ import annotations

from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError

from content.models import PrintExam, PrintExamScan

from .booklet import subject_groups_for_exam
from .exam_guard import missing_answers
from .grading import grade_print_exam
from .omr import read_optical_form
from .print_options import resolved_print_options

MAX_BULK_FILES = 40


def read_form_image(exam: PrintExam, image: Image.Image) -> dict:
    return read_optical_form(
        image,
        question_count=exam.question_count,
        groups=subject_groups_for_exam(exam) or None,
    )


def resolved_scan_booklet_kind(exam: PrintExam, detected: str = "") -> str:
    options = resolved_print_options(exam)
    if not options.get("make_ab_booklets"):
        return "A"
    return "B" if (detected or "").strip().upper() == "B" else "A"


def save_scan(
    exam: PrintExam,
    *,
    answers: dict,
    student_no: str = "",
    student_name: str = "",
    image: Image.Image | None = None,
    upload=None,
    booklet_kind: str = "A",
) -> PrintExamScan:
    kind = "B" if (booklet_kind or "A").upper() == "B" else "A"
    report = grade_print_exam(exam, answers or {}, booklet_kind=kind)
    scan = PrintExamScan(
        exam=exam,
        student_name=(student_name or "")[:120],
        student_no=(student_no or "")[:8],
        answers=answers or {},
        booklet_kind=kind,
        topic_report=report,
    )
    saved = False
    if upload is not None:
        try:
            upload.seek(0)
            name = getattr(upload, "name", "") or "scan.jpg"
            scan.image.save(name[-80:], ContentFile(upload.read()), save=False)
            saved = True
        except Exception:
            saved = False
    if not saved and image is not None:
        buf = BytesIO()
        image.convert("RGB").save(buf, format="JPEG", quality=85)
        scan.image.save(
            f"scan_{exam.public_token}.jpg",
            ContentFile(buf.getvalue()),
            save=False,
        )
    scan.save()
    return scan


def scan_from_upload(exam: PrintExam, upload, *, student_name: str = "") -> PrintExamScan:
    if missing_answers(exam):
        raise ValueError("Bu denemenin cevap anahtarı henüz tamamlanmadı. Lütfen daha sonra deneyin.")
    try:
        upload.seek(0)
        image = Image.open(upload)
        image.load()
    except (OSError, UnidentifiedImageError) as exc:
        raise ValueError("Fotoğraf okunamadı. Dört köşe karesi görünsün.") from exc
    result = read_form_image(exam, image)
    return save_scan(
        exam,
        answers=result.get("answers") or {},
        student_no=(result.get("student_no") or "").strip(),
        student_name=student_name,
        image=image,
        upload=upload,
        booklet_kind=resolved_scan_booklet_kind(exam, result.get("booklet_kind") or ""),
    )


def bulk_scan_uploads(exam: PrintExam, files) -> tuple[int, list[str]]:
    ok = 0
    errors: list[str] = []
    for upload in list(files)[:MAX_BULK_FILES]:
        name = getattr(upload, "name", "dosya") or "dosya"
        try:
            scan_from_upload(exam, upload)
            ok += 1
        except Exception as exc:
            errors.append(f"{name}: {str(exc)[:160]}")
    return ok, errors
