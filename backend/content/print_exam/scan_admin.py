"""Panelde okunan karnelerin listesi ve dosya adından öğrenci adı."""

from __future__ import annotations

import re
from pathlib import PurePath

from django.core.paginator import Paginator
from django.urls import reverse

from .karne_access import karne_key

PAGE_SIZE = 40
_GENERIC = re.compile(
    r"^(img|image|dsc|dscn|dscf|pxl|mvimg|photo|foto|fotoğraf|fotograf|resim|görsel|gorsel|"
    r"scan|scanner|tarama|taranan|camscanner|screenshot|ekran|whatsapp|wa|file|dosya|doc|"
    r"document|belge|page|sayfa|form|optik|optical|camera|kamera|capture|untitled|adsız|"
    r"adsiz|isimsiz|signal|telegram|blob|download|indir|f|pic|picture|snap|new|yeni|adobe|"
    r"microsoft|lens|wp|received|processed|scaled|resized|temp|tmp|test|deneme|vid|fb|mmexport|"
    r"kopya|copy|karnesi|karne|öğrenci|ogrenci|student)\b",
    re.I,
)


def name_from_file(filename: str) -> str:
    """«ayse_yilmaz.jpg» → «ayse yilmaz». Kamera ve tarayıcı adları boş döner."""
    stem = PurePath((filename or "").replace("\\", "/")).stem
    text = re.sub(r"[_\-.]+", " ", stem)
    text = re.sub(r"\s*\(\d+\)\s*$", "", text).strip()
    text = re.sub(r"^\d+\s+", "", text)
    text = re.sub(r"\s+", " ", text)
    low = text.replace("İ", "i").replace("I", "ı").lower()
    if _GENERIC.match(low) or _GENERIC.match(text.lower()):
        return ""
    words = text.split(" ")
    if not 1 <= len(words) <= 5 or not all(w.isalpha() and len(w) > 1 for w in words):
        return ""
    if len(words) == 1 and len(text) < 3:
        return ""
    return text[:120]


def bulk_error_messages(errors: list[str]) -> list[str]:
    """Aynı nedenle okunamayan dosyaları tek mesajda toplar; hiçbiri gizlenmez."""
    if len(errors) <= 5:
        return list(errors)
    groups: dict[str, list[str]] = {}
    for err in errors:
        name, _, reason = err.partition(": ")
        groups.setdefault(reason, []).append(name)
    return [
        f"{len(names)} form okunamadı ({reason}): {', '.join(names)}"
        for reason, names in groups.items()
    ]


def scan_page(exam, request) -> dict:
    if not exam or not exam.pk:
        return {"scans": [], "scan_pager": None}
    page = Paginator(exam.scans.order_by("-created_at", "-id"), PAGE_SIZE).get_page(
        request.GET.get("karne_sayfa")
    )
    rows = list(page.object_list)
    for scan in rows:
        scan.karne_url = reverse(
            "print_exam_parent_karne",
            kwargs={"token": exam.public_token, "scan_key": karne_key(scan)},
        )
    return {"scans": rows, "scan_pager": page}
