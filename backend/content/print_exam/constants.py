"""Fiziki deneme sabitleri — matbaa A4, taşma, optik form."""

from __future__ import annotations

# A4 trim + her kenarda 3 mm taşma (CMYK ofset).
PAGE_W_MM = 210.0
PAGE_H_MM = 297.0
BLEED_MM = 3.0
SHEET_W_MM = PAGE_W_MM + BLEED_MM * 2
SHEET_H_MM = PAGE_H_MM + BLEED_MM * 2

GRADE_CHOICES = [(n, f"{n}. sınıf") for n in range(1, 5)]
OPTIONS = "ABCD"  # İlkokul 4. sınıf: dört şık
OPTION_SET = frozenset(OPTIONS)
STUDENT_NO_DIGITS = 4
MAX_QUESTIONS = 70  # İlkokul denemesi tavanı
MAX_POOL_QUESTIONS = 120  # PDF’den havuza tek seferde alınacak soru
DEFAULT_DURATION_MINUTES = 90
TOKEN_LENGTH = 12
OMR_PX_PER_MM = 10  # 2100×2970 kanonik okuma tuvali
QUESTIONS_PER_SHEET = 8  # A4 iki sütun × 4; forma montajı yok, sıra 1…n
SHEET_MULTIPLE = 4  # Matbaa A3 kitapçık: toplam sayfa 4'ün katı
