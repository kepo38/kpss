"""Karne adresi tahmin edilemez: numaranın yanında imzalı anahtar taşır."""

from __future__ import annotations

from django.http import Http404
from django.utils.crypto import constant_time_compare, salted_hmac

from content.models import PrintExamScan

_SALT = "print_exam.karne"


def karne_key(scan: PrintExamScan) -> str:
    sig = salted_hmac(_SALT, f"{scan.exam_id}:{scan.pk}", algorithm="sha256").hexdigest()
    return f"{scan.pk}-{sig[:32]}"


def scan_for_key(exam, key: str) -> PrintExamScan:
    raw, _, sig = (key or "").partition("-")
    if not sig or not raw.isascii() or not raw.isdigit() or len(raw) > 18:
        raise Http404()
    scan = PrintExamScan.objects.filter(pk=int(raw), exam=exam).first()
    if scan is None or not constant_time_compare(karne_key(scan), key):
        raise Http404()
    return scan
