"""Kitapçık sayfasına serbest görsel — doğrulama, ölçü, sayfa eşlemesi."""

from __future__ import annotations

import re
from io import BytesIO

from django.db.models.signals import pre_delete
from django.dispatch import receiver
from PIL import Image

from content.models import PrintExam, PrintExamFloatImage

from .constants import SHEET_H_MM, SHEET_W_MM

PAGE_KEY_RE = re.compile(r"^(cover|optical|back|q-\d+|key-\d+|sol-\d+)$")
ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".svg"}
ALLOWED_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/svg+xml",
}
MAX_BYTES = 6 * 1024 * 1024
MIN_MM = 8.0
DEFAULT_W_MM = 50.0
SVG_BAD = re.compile(
    r"<\s*script|on\w+\s*=|javascript:|<\s*foreignObject",
    re.IGNORECASE,
)


def normalize_kind(raw: str) -> str:
    return "B" if (raw or "").strip().upper() == "B" else "A"


def valid_page_key(raw: str) -> str:
    key = (raw or "").strip()
    return key if PAGE_KEY_RE.match(key) else ""


def clamp_box(x_mm, y_mm, w_mm, h_mm) -> tuple[float, float, float, float]:
    try:
        x = float(x_mm)
        y = float(y_mm)
        w = float(w_mm)
        h = float(h_mm)
    except (TypeError, ValueError):
        x, y, w, h = 40.0, 40.0, DEFAULT_W_MM, 40.0
    w = min(max(w, MIN_MM), SHEET_W_MM)
    h = min(max(h, MIN_MM), SHEET_H_MM)
    x = min(max(x, 0.0), SHEET_W_MM - w)
    y = min(max(y, 0.0), SHEET_H_MM - h)
    return round(x, 2), round(y, 2), round(w, 2), round(h, 2)


def _ext(name: str) -> str:
    raw = (name or "").lower()
    dot = raw.rfind(".")
    return raw[dot:] if dot >= 0 else ""


def validate_upload(upload) -> str:
    if not upload:
        return "Görsel dosyası gerekli."
    if getattr(upload, "size", 0) > MAX_BYTES:
        return "Görsel 6 MB sınırını aşıyor."
    ext = _ext(getattr(upload, "name", ""))
    ctype = (getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
    if ext not in ALLOWED_EXT and ctype not in ALLOWED_TYPES:
        return "Yalnızca PNG, JPG veya SVG yüklenebilir."
    if ext == ".svg" or ctype == "image/svg+xml":
        raw = upload.read()
        upload.seek(0)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return "SVG okunamadı."
        if "<svg" not in text.lower():
            return "Geçerli bir SVG değil."
        if SVG_BAD.search(text):
            return "Bu SVG güvenlik nedeniyle kabul edilmedi."
        return ""
    try:
        raw = upload.read()
        upload.seek(0)
        with Image.open(BytesIO(raw)) as im:
            im.verify()
    except Exception:
        upload.seek(0)
        return "Görsel okunamadı. PNG veya JPG deneyin."
    upload.seek(0)
    return ""


def default_box(upload) -> tuple[float, float, float, float]:
    w = DEFAULT_W_MM
    h = 40.0
    ext = _ext(getattr(upload, "name", ""))
    if ext != ".svg":
        try:
            raw = upload.read()
            upload.seek(0)
            with Image.open(BytesIO(raw)) as im:
                pw, ph = im.size
            if pw > 0 and ph > 0:
                h = w * (ph / pw)
        except Exception:
            upload.seek(0)
    return clamp_box(40.0, 40.0, w, h)


def serialize_float(row: PrintExamFloatImage) -> dict:
    return {
        "id": row.pk,
        "page_key": row.page_key,
        "booklet_kind": row.booklet_kind,
        "url": row.image.url if row.image else "",
        "x_mm": row.x_mm,
        "y_mm": row.y_mm,
        "w_mm": row.w_mm,
        "h_mm": row.h_mm,
    }


def floats_by_page(exam: PrintExam | None, kind: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if not exam or not exam.pk:
        return out
    kind = normalize_kind(kind)
    for row in exam.float_images.filter(booklet_kind=kind):
        out.setdefault(row.page_key, []).append(serialize_float(row))
    return out


@receiver(pre_delete, sender=PrintExamFloatImage)
def _delete_float_file(sender, instance: PrintExamFloatImage, **kwargs) -> None:
    if instance.image:
        instance.image.delete(save=False)
