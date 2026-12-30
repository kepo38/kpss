"""Altı paket türünün kuralları: fasikül sayısı, hafta sınırı, sarmal oran."""

from __future__ import annotations

from .constants import DEFAULT_DURATION_MINUTES, MAX_QUESTIONS
from .curriculum_weeks import (
    CALENDAR_GRADES,
    FIRST_WEEK,
    LAST_TOPIC_WEEK,
    LAST_WEEK,
    TERM_END_WEEK,
    month_by_order,
    week_label,
)
from .mix_profiles import STANDARD

MONTHLY = "MONTHLY_PROCESS"
PROJECT = "PROJECT_SCHOOL_PREP"
TERM_FINAL = "TERM_FINAL_GENERAL"
SEMESTER = "SEMESTER_PACK"
SUMMER = "SUMMER_PREP_PACK"
INSTITUTIONAL = "INSTITUTIONAL_SINGLE"

ROLE_SPIRAL = "SARMAL_TARAMA"
ROLE_GENERAL = "GENEL_DENEME"
ROLE_LABELS = {ROLE_SPIRAL: "Sarmal tarama", ROLE_GENERAL: "Genel deneme"}

INDIVIDUAL = "individual"
CORPORATE = "institutional"
REPORT_LABELS = {INDIVIDUAL: "Bireysel", CORPORATE: "Kurumsal"}

DEFAULT_TOTAL = 60
TOTAL_CHOICES = (60, 65, 100)
SPIRAL_NEW_SHARES = (50, 60, 70, 40)

PRODUCT_TYPES: dict[str, dict] = {
    MONTHLY: {
        "name": "Aylık Süreç Değerlendirme",
        "count_label": "4 fasikül (3 sarmal + 1 genel)",
        "rule": "Seçilen ayın konuları ve önceki haftaların tekrarı. İleri haftalar kilitli.",
        "report": "Bireysel karne",
        "counts": (4,),
        "code": "SUREC",
        "prefix": "F",
    },
    PROJECT: {
        "name": "Proje & Özel Okul / Bursluluk",
        "count_label": "1 veya 3 fasikül",
        "rule": "Hedef haftaya kadar tüm konular, yüksek zorlukta sorular.",
        "report": "Bireysel veya kurumsal",
        "counts": (1, 3),
        "code": "PROJE",
        "prefix": "D",
    },
    TERM_FINAL: {
        "name": "Dönem / Yıl Sonu Genel",
        "count_label": "1 fasikül",
        "rule": "1. dönem sonu (1–18. hafta) veya yıl sonu (1–36. hafta).",
        "report": "Bireysel karne",
        "counts": (1,),
        "code": "GENEL",
        "prefix": "D",
    },
    SEMESTER: {
        "name": "Sömestr (Yarıyıl) Paketi",
        "count_label": "3 veya 5 fasikül",
        "rule": "Yalnızca 1. dönem (1–18. hafta). 2. dönem konuları kilitli.",
        "report": "Bireysel karne",
        "counts": (3, 5),
        "code": "SOMESTR",
        "prefix": "P",
    },
    SUMMER: {
        "name": "Yaz Tatili / Üst Sınıfa Hazırlık",
        "count_label": "4 veya 6 fasikül",
        "rule": "Tüm yılın (1–36. hafta) konuları.",
        "report": "Bireysel karne",
        "counts": (4, 6),
        "code": "YAZ",
        "prefix": "P",
    },
    INSTITUTIONAL: {
        "name": "Kurumsal / Serbest Deneme",
        "count_label": "1 fasikül (A/B kitapçık)",
        "rule": "Hafta aralığını ve soru sayısını siz seçersiniz.",
        "report": "Kurumsal karne",
        "counts": (1,),
        "code": "KURUM",
        "prefix": "D",
    },
}

_COUNTS_60 = {
    4: {
        "ilk-turkce": 14,
        "ilk-matematik": 14,
        "ilk-fen": 13,
        "ilk-sosyal": 9,
        "ilk-din": 5,
        "ilk-ingilizce": 5,
    },
    3: {
        "ilk3-turkce": 14,
        "ilk3-matematik": 14,
        "ilk3-fen": 14,
        "ilk3-hayat": 13,
        "ilk3-ingilizce": 5,
    },
}

_PAST_LABEL = {2: "Eylül", 4: "1-11. Hf", 6: "1. Dönem"}


class PackageError(ValueError):
    pass


def product_cards() -> list[dict]:
    return [{"key": key, **spec} for key, spec in PRODUCT_TYPES.items()]


def subject_split(grade: int, total: int) -> dict[str, int]:
    if total == DEFAULT_TOTAL:
        return dict(_COUNTS_60[grade])
    from .assemble import subject_targets

    return {slug: count for slug, _name, count in subject_targets(grade)}


def total_choices() -> list[dict]:
    return [{"value": n, "enabled": n <= MAX_QUESTIONS} for n in TOTAL_CHOICES]


def _int(params, key: str, default: int, low: int, high: int, label: str) -> int:
    raw = str(params.get(key) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise PackageError(f"{label} sayı olmalı.") from None
    if not low <= value <= high:
        raise PackageError(f"{label} {low} ile {high} arasında olmalı.")
    return value


def _choice(params, key: str, choices, label: str):
    raw = str(params.get(key) or "").strip()
    if not raw:
        return choices[0]
    for choice in choices:
        if str(choice) == raw:
            return choice
    raise PackageError(f"{label} için geçersiz seçim.")


def _monthly_title(grade: int, month: dict, index: int) -> str:
    order = month["order"]
    if month["is_final_review_month"]:
        if index == 4:
            return "Büyük Yıl Sonu Final Denemesi"
        head = "4. Sınıfa Hazırlık & Genel Prova" if grade == 3 else "Proje Okulu & Bursluluk Provası"
        return f"{head} {index}"
    if index == 4:
        if order == 5:
            return "1. Dönem Sonu Genel Değerlendirme"
        title = f"{month['name']} Ay Sonu Genel Deneme"
        return f"{title} (1-{month['week_end']}. Hf)" if order in (4, 9) else title
    start = month["week_start"]
    end = min(start + index - 1, month["week_end"])
    weeks = f"{start}. Hf" if end == start else f"{start}-{end}. Hf"
    past = _PAST_LABEL.get(order, "Geçmiş")
    if order == 1:
        past = f"{grade - 1}. Sınıf" if index == 1 else ""
    scope = f"{weeks} + {past}" if past else weeks
    return f"{month['name']} Sarmal Tarama {index} ({scope})"


def _booklet(title: str, start: int, end: int, role: str = ROLE_GENERAL, **extra) -> dict:
    return {
        "title": title,
        "week_limit_start": start,
        "week_limit_end": end,
        "exam_role": role,
        "new_week_start": None,
        "new_share": None,
        **extra,
    }


def _monthly_booklets(grade: int, month: dict) -> list[dict]:
    rows = []
    for index, share in enumerate(SPIRAL_NEW_SHARES, start=1):
        role = ROLE_GENERAL if index == 4 else ROLE_SPIRAL
        title = _monthly_title(grade, month, index)
        if month["is_final_review_month"]:
            rows.append(_booklet(title, FIRST_WEEK, LAST_TOPIC_WEEK, role))
            continue
        start = month["week_start"]
        end = month["week_end"] if index == 4 else min(start + index - 1, month["week_end"])
        rows.append(
            _booklet(
                title,
                FIRST_WEEK,
                end,
                role,
                new_week_start=start,
                new_share=share if start > FIRST_WEEK else 100,
            )
        )
    return rows


def build_plan(grade, product_type: str, params) -> dict:
    """Sihirbaz girdilerini doğrular ve üretilecek fasikülleri döndürür."""
    if str(grade) not in {str(g) for g in CALENDAR_GRADES}:
        raise PackageError("Bu sınıf için haftalık müfredat yok.")
    grade = int(grade)
    spec = PRODUCT_TYPES.get(product_type)
    if spec is None:
        raise PackageError("Paket türü seçin.")

    count = _choice(params, "count", spec["counts"], "Fasikül sayısı")
    duration = _int(params, "duration", DEFAULT_DURATION_MINUTES, 10, 180, "Süre")
    total = DEFAULT_TOTAL
    profile = STANDARD
    report = INDIVIDUAL
    month = None
    group = f"{grade}S-{spec['code']}"
    school = ""

    if product_type == MONTHLY:
        month = month_by_order(params.get("month") or 1)
        if month is None:
            raise PackageError("Ay seçin.")
        group = f"{grade}S-{month['code']}-{spec['code']}"
        booklets = _monthly_booklets(grade, month)
    elif product_type == PROJECT:
        end = _int(params, "week_end", LAST_WEEK, FIRST_WEEK, LAST_WEEK, "Hedef hafta")
        profile = _choice(params, "difficulty", ("high", "very_high", STANDARD), "Zorluk")
        report = _choice(params, "report_mode", (INDIVIDUAL, CORPORATE), "Karne modu")
        booklets = [
            _booklet(f"Proje Okulu & Bursluluk Denemesi {i}", FIRST_WEEK, end)
            for i in range(1, count + 1)
        ]
    elif product_type == TERM_FINAL:
        end = _choice(params, "scope", (TERM_END_WEEK, LAST_WEEK), "Kapsam")
        if end == TERM_END_WEEK:
            group, title = f"{grade}S-DONEM1", "1. Dönem Sonu Genel Deneme"
        else:
            group, title = f"{grade}S-YILSONU", "Yıl Sonu Genel Deneme"
        booklets = [_booklet(title, FIRST_WEEK, end)]
    elif product_type == SEMESTER:
        booklets = [
            _booklet(f"Sömestr Paketi {i}", FIRST_WEEK, TERM_END_WEEK)
            for i in range(1, count + 1)
        ]
    elif product_type == SUMMER:
        booklets = [
            _booklet(f"Yaz Tatili Hazırlık {i}", FIRST_WEEK, LAST_WEEK)
            for i in range(1, count + 1)
        ]
    else:
        start = _int(params, "week_start", FIRST_WEEK, FIRST_WEEK, LAST_WEEK, "Başlangıç haftası")
        end = _int(params, "week_end", LAST_WEEK, FIRST_WEEK, LAST_WEEK, "Bitiş haftası")
        if start > end:
            raise PackageError("Başlangıç haftası bitiş haftasından sonra olamaz.")
        total = _choice(params, "total", TOTAL_CHOICES, "Soru sayısı")
        if total > MAX_QUESTIONS:
            raise PackageError(f"Optik form en fazla {MAX_QUESTIONS} soru alır.")
        report = CORPORATE
        school = str(params.get("school_name") or "").strip()[:160]
        title = str(params.get("title") or "").strip()[:150] or "Kurumsal Deneme"
        booklets = [_booklet(title, start, end)]

    for index, row in enumerate(booklets, start=1):
        row["index"] = index
        row["suffix"] = f"{spec['prefix']}{index}"
    return {
        "grade": grade,
        "product_type": product_type,
        "product_name": spec["name"],
        "group": group,
        "month": month,
        "month_name": month["name"] if month else "",
        "count": count,
        "total_questions": total,
        "subject_counts": subject_split(grade, total),
        "duration_minutes": duration,
        "difficulty_profile": profile,
        "report_mode": report,
        "make_ab_booklets": report == CORPORATE,
        "school_name": school,
        "allow_reuse": str(params.get("allow_reuse") or "") == "1",
        "week_start": min(b["week_limit_start"] for b in booklets),
        "week_end": max(b["week_limit_end"] for b in booklets),
        "booklets": booklets,
    }


def scope_text(row: dict) -> str:
    start, end = row["week_limit_start"], row["week_limit_end"]
    new_start = row.get("new_week_start")
    if not new_start:
        return f"{week_label(start, end)} konuları"
    share = row.get("new_share") or 100
    if share >= 100 or new_start <= FIRST_WEEK:
        return f"{week_label(new_start, end)} konuları (önceki hafta yok)"
    return (
        f"%{share} {week_label(new_start, end)} + "
        f"%{100 - share} {week_label(FIRST_WEEK, new_start - 1)} tekrarı"
    )
