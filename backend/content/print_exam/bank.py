"""İlkokul soru havuzu — KPSS müfredatından ayrı."""

from __future__ import annotations

from content.models import Question, Subject, Topic

ILKOKUL_CURRICULUM = (
    (
        "ilk-turkce",
        "Türkçe",
        10,
        (
            ("ilk-tr-okuma", "Okuma"),
            ("ilk-tr-dil", "Dil bilgisi"),
            ("ilk-tr-yazim", "Yazım ve noktalama"),
        ),
    ),
    (
        "ilk-matematik",
        "Matematik",
        20,
        (
            ("ilk-mat-sayilar", "Doğal sayılar"),
            ("ilk-mat-kesir", "Kesirlerle işlemler"),
            ("ilk-mat-geometri", "Geometri"),
            ("ilk-mat-olcme", "Ölçme"),
        ),
    ),
    (
        "ilk-fen",
        "Fen Bilimleri",
        30,
        (
            ("ilk-fen-madde", "Maddeyi tanıyalım"),
            ("ilk-fen-canli", "Canlılar"),
            ("ilk-fen-dunya", "Dünya ve evren"),
        ),
    ),
    (
        "ilk-sosyal",
        "Sosyal Bilgiler",
        40,
        (
            ("ilk-sos-milli", "Millî mücadele"),
            ("ilk-sos-cografya", "Yaşadığımız yer"),
            ("ilk-sos-vatandas", "Vatandaşlık"),
        ),
    ),
    (
        "ilk-din",
        "Din Kültürü",
        45,
        (
            ("ilk-din-inanc", "İnanç"),
            ("ilk-din-peygamber", "Hz. Muhammed"),
            ("ilk-din-ibadet", "İbadet ve dua"),
            ("ilk-din-ahlak", "Ahlak"),
        ),
    ),
    (
        "ilk-ingilizce",
        "İngilizce",
        50,
        (
            ("ilk-ing-kelime", "Kelime"),
            ("ilk-ing-okuma", "Okuma"),
        ),
    ),
)


def ilkokul_seed_topic_slugs() -> set[str]:
    return {slug for _a, _b, _c, topics in ILKOKUL_CURRICULUM for slug, _name in topics}


def ilkokul_subjects():
    return Subject.objects.filter(is_active=True).ilkokul_bank().order_by(
        "sort_order", "name"
    )


def ilkokul_questions():
    return Question.objects.filter(
        topic__subject__content_bank=Subject.BANK_ILKOKUL
    ).select_related("topic", "topic__subject")


def ensure_ilkokul_curriculum() -> int:
    """Yoksa 4. sınıf ders/konu iskeletini oluşturur. KPSS slug’larına dokunmaz."""
    created = 0
    for slug, name, order, topics in ILKOKUL_CURRICULUM:
        subject, was = Subject.objects.get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "sort_order": order,
                "is_active": True,
                "content_bank": Subject.BANK_ILKOKUL,
            },
        )
        if was:
            created += 1
        elif subject.content_bank != Subject.BANK_ILKOKUL:
            subject.content_bank = Subject.BANK_ILKOKUL
            subject.save(update_fields=["content_bank"])
        for t_i, (t_slug, t_name) in enumerate(topics):
            _, t_was = Topic.objects.get_or_create(
                subject=subject,
                slug=t_slug,
                defaults={
                    "name": t_name,
                    "sort_order": t_i,
                    "is_active": True,
                },
            )
            if t_was:
                created += 1
    return created
