"""Karne sayfasındaki «WhatsApp'ta paylaş» bağlantısı."""

from __future__ import annotations

from urllib.parse import quote

from django.utils.formats import localize

from .booklet import parent_scan_url


def _num(report: dict, key: str) -> str:
    value = report.get(key)
    return localize(0 if value is None else value)


def karne_share_text(exam, scan, report: dict, url: str) -> str:
    lines = [f"*{exam.title}* karnesi"]
    name = (scan.student_name or "").strip()
    if name:
        lines.append(name)
    lines += [
        f"Doğru: {_num(report, 'correct')}/{_num(report, 'total')} · "
        f"Yanlış: {_num(report, 'wrong')} · Boş: {_num(report, 'blank')}",
        f"Net: {_num(report, 'net')} · Başarı: %{_num(report, 'percent')}",
        "",
        f"Ayrıntılı karne: {url}",
    ]
    return "\n".join(lines)


def whatsapp_share_url(request, exam, scan, scan_key: str, report: dict) -> str:
    """Yayında olmayan denemenin karnesini alıcı açamaz; bağlantı verilmez."""
    if not exam.is_published:
        return ""
    url = f"{parent_scan_url(exam, request)}karne/{scan_key}/"
    return "https://wa.me/?text=" + quote(karne_share_text(exam, scan, report, url), safe="")
