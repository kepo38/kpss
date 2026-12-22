"""Kitapçık ön kapağı — tasarım sabit, yazılar panelden."""

from __future__ import annotations

from typing import Any

from content.models import PrintExam

# key, etiket, maxlength
COVER_FIELDS: tuple[tuple[str, str, int], ...] = (
    ("ribbon", "Üst şerit", 90),
    ("ribbon_sub", "Üst şerit alt satır", 90),
    ("year_badge", "Yıl rozeti", 8),
    ("kicker", "Ana başlık (büyük)", 48),
    ("audience", "Hedef satırı", 90),
    ("product", "Ürün adı", 48),
    ("grade_banner", "Sınıf bandı", 24),
    ("pack", "Paket rozeti", 48),
    ("issue", "Deneme adı / no", 56),
    ("stats", "Soru ve süre", 48),
    ("subjects", "Ders satırı", 180),
    ("feat_1", "Özellik 1", 48),
    ("feat_2", "Özellik 2", 48),
    ("feat_3", "Özellik 3", 48),
    ("feat_4", "Özellik 4", 48),
    ("name_label", "Ad soyad etiketi", 40),
    ("school_label", "Okul etiketi", 56),
    ("no_label", "Numara etiketi", 16),
    ("candidate_label", "Aday no etiketi", 40),
    ("qr_caption", "Karekod notu", 40),
)

BACK_FIELDS: tuple[tuple[str, str, int], ...] = (
    ("back_banner", "Arka kapak başlık", 48),
    ("back_pack_line", "Paket satırı", 56),
    ("back_audience", "Hedef satırı (arka)", 72),
    ("back_card_1", "Kart 1 başlık", 24),
    ("back_card_1_sub", "Kart 1 alt", 56),
    ("back_card_2", "Kart 2 başlık", 24),
    ("back_card_2_sub", "Kart 2 alt", 56),
    ("back_card_3", "Kart 3 başlık", 24),
    ("back_card_3_sub", "Kart 3 alt", 56),
    ("back_section", "Orta bölüm başlık", 56),
    ("back_bullet_1", "Madde 1", 72),
    ("back_bullet_2", "Madde 2", 72),
    ("back_bullet_3", "Madde 3", 72),
    ("back_legal", "Yasal şerit", 90),
    ("back_copyright", "Telif notu", 160),
    ("back_barcode", "Barkod alt yazı", 40),
    ("back_qr_caption", "Arka karekod notu", 48),
)

COVER_DEFAULTS = {
    "ribbon": "TÜRKİYE YÜZYILI MAARİF MODELİ'NE UYGUN",
    "ribbon_sub": "BECERİ TEMELLİ VE YENİ NESİL SORULAR",
    "year_badge": "2027",
    "kicker": "TÜRKİYE GENELİ",
    "audience": "PROJE OKULLARI & ÖZEL OKULLARA HAZIRLIK",
    "product": "DENEME SINAVI",
    "grade_banner": "",
    "pack": "SÖMESTR DENEME PAKETİ",
    "issue": "",
    "stats": "",
    "subjects": (
        "Türkçe • Matematik • Fen Bilimleri • Sosyal Bilgiler"
        " • Din Kültürü ve Ahlak Bilgisi • İngilizce"
    ),
    "feat_1": "YENİ NESİL BECERİ TEMELLİ SORULAR",
    "feat_2": "TAMAMI VİDEO ÇÖZÜMLÜ",
    "feat_3": "TÜRKİYE GENELİ SIRALAMA & KARNE",
    "feat_4": "OPTİK OKUMA & QR KOD UYGULU",
    "name_label": "Öğrencinin Adı Soyadı",
    "school_label": "Okulu / Sınıfı / Şubesi",
    "no_label": "No",
    "candidate_label": "Aday Numarası",
    "qr_caption": "Çözümler İçin Okutunuz",
    "back_banner": "",
    "back_pack_line": "HER AY 3'LÜ DENEME PAKETİ",
    "back_audience": "Proje ve Özel Okullara Hazırlık",
    "back_card_1": "KAZANIM",
    "back_card_1_sub": "Temel Seviye & Kazanım Analizi",
    "back_card_2": "BECERİ",
    "back_card_2_sub": "Yeni Nesil & Beceri Temelli Sorular",
    "back_card_3": "SINAV PROVASI",
    "back_card_3_sub": "Gerçek Sınav Simülasyonu",
    "back_section": "KAZANIM KARNE & VİDEO ÇÖZÜM",
    "back_bullet_1": "Kazanım Analizli Dijital Karne",
    "back_bullet_2": "Detaylı Soru Çözüm Videoları",
    "back_bullet_3": "Türkiye Geneli Sıralama & İstatistik",
    "back_legal": "5846 SAYILI KANUN KAPSAMINDA ÇOĞALTILAMAZ · KVKK UYUMLU",
    "back_copyright": "Bu eserin tüm hakları saklıdır. Kısmen de olsa çoğaltılamaz, izinsiz paylaşılamaz.",
    "back_barcode": "AKADEMİK DENEME SERİSİ",
    "back_qr_caption": "ÇÖZÜM & KARNE QR · Çözümler ve sonuçlar için okutunuz",
}

HIDE = "-"

# Basılı orijinal afişteki sabitler. Harf, toplam soru ve süre aynıysa o alanlar yeniden çizilmez.
COVER_ART_KIND = "A"
COVER_ART_QUESTIONS = 60
COVER_ART_MINUTES = 90


def cover_overlay_state(exam: PrintExam | None, booklet_kind: str) -> dict[str, bool | str]:
    """Ön kapakta değişen harf, toplam soru sayısı ve süre ayrıca basılır."""
    kind = (booklet_kind or COVER_ART_KIND).strip().upper() or COVER_ART_KIND
    questions = 0
    minutes = COVER_ART_MINUTES
    if exam is not None:
        try:
            questions = int(exam.question_count or 0)
        except Exception:
            questions = 0
        minutes = int(getattr(exam, "duration_minutes", None) or COVER_ART_MINUTES)
    return {
        "kind": kind,
        "show_kind": kind != COVER_ART_KIND,
        "show_stats": questions != COVER_ART_QUESTIONS or minutes != COVER_ART_MINUTES,
    }


def auto_cover(exam: PrintExam | None) -> dict[str, str]:
    grade = getattr(exam, "grade", None) or 4
    title = (getattr(exam, "title", None) or "").strip()
    duration = getattr(exam, "duration_minutes", None) or 90
    n = 0
    if exam is not None and getattr(exam, "pk", None):
        try:
            n = exam.question_count
        except Exception:
            n = 0
    stats = f"{n} SORU · {duration} DAKİKA" if n else f"{duration} DAKİKA"
    school = (getattr(exam, "school_name", None) or "").strip()
    return {
        "grade_banner": f"{grade}. SINIF",
        "issue": title.upper() if title else "DENEME - 1",
        "stats": stats,
        "back_banner": (school or title or "İLKOKUL DENEME").upper(),
    }


def resolved_cover(exam: PrintExam | None) -> dict[str, str]:
    """Basılacak yazılar. Boş alan = varsayılan; tek tire (-) = gizle."""
    stored = getattr(exam, "cover", None) if exam is not None else None
    if not isinstance(stored, dict):
        stored = {}
    auto = auto_cover(exam)
    out: dict[str, str] = {}
    for key, default in COVER_DEFAULTS.items():
        raw = stored.get(key)
        if raw is None or str(raw).strip() == "":
            out[key] = (auto.get(key) or default or "").strip()
        elif str(raw).strip() == HIDE:
            out[key] = ""
        else:
            out[key] = str(raw).strip()
    return out


def cover_from_post(post: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, _label, maxlen in (*COVER_FIELDS, *BACK_FIELDS):
        out[key] = (post.get(f"cover_{key}") or "").strip()[:maxlen]
    return out


def _form_rows(exam: PrintExam | None, fields) -> list[dict[str, Any]]:
    shown = resolved_cover(exam)
    stored = getattr(exam, "cover", None) if exam is not None else None
    if not isinstance(stored, dict):
        stored = {}
    rows = []
    for key, label, maxlen in fields:
        raw = stored.get(key)
        if raw is None or str(raw).strip() == "":
            value = shown.get(key, "")
        else:
            value = str(raw).strip()
        rows.append(
            {
                "key": key,
                "label": label,
                "maxlength": maxlen,
                "value": value,
                "name": f"cover_{key}",
            }
        )
    return rows


def cover_form_rows(exam: PrintExam | None) -> list[dict[str, Any]]:
    return _form_rows(exam, COVER_FIELDS)


def back_cover_form_rows(exam: PrintExam | None) -> list[dict[str, Any]]:
    return _form_rows(exam, BACK_FIELDS)
