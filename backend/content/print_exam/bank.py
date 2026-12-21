"""İlkokul soru havuzu — KPSS müfredatından ayrı."""

from __future__ import annotations

from content.models import Question, Subject, Topic

ILKOKUL_CURRICULUM = (
    (
        "ilk-turkce",
        "Türkçe",
        10,
        (
            ("ilk-tr-gercek-mecaz", "Gerçek ve Mecaz Anlamlı Sözcükler"),
            ("ilk-tr-cok-anlam", "Sözcükte Çok Anlamlılık"),
            ("ilk-tr-atasozu", "Atasözleri ve Deyimler (Metin Yorumlama)"),
            ("ilk-tr-amac-neden", "Amaç-Sonuç ve Neden-Sonuç Cümleleri"),
            ("ilk-tr-oznel-nesnel", "Öznel ve Nesnel Yargılar"),
            ("ilk-tr-ana-dusunce", "Paragrafta Ana Düşünce"),
            ("ilk-tr-akis", "Paragrafta Anlam Bütünlüğü (Akışı Bozan Cümle)"),
            ("ilk-tr-metinler-arasi", "Metinler Arası Karşılaştırma ve Çıkarım"),
            ("ilk-tr-grafik", "Grafik ve Tablo Okuma"),
            ("ilk-tr-sozel-mantik", "Sözel Mantık ve Sıralama"),
            ("ilk-tr-gorsel-sifre", "Görsel Şifre ve Akıl Yürütme"),
            ("ilk-tr-yazim-kurallari", "Yazım Kuralları (Özel İsimlerin Yazımı)"),
            ("ilk-tr-de-ki", 'Bağlaç ve Ek Olan "de / ki"nin Yazımı'),
            ("ilk-tr-noktalama", "Noktalama İşaretleri"),
            ("ilk-tr-ses", "Ses Bilgisi (Ünlü Düşmesi / Ünsüz Yumuşaması)"),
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
            topic, t_was = Topic.objects.get_or_create(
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
            elif subject.slug == "ilk-turkce" and topic.is_active:
                fields = []
                if topic.name != t_name:
                    topic.name = t_name
                    fields.append("name")
                if topic.sort_order != t_i:
                    topic.sort_order = t_i
                    fields.append("sort_order")
                if fields:
                    topic.save(update_fields=fields)
        if subject.slug == "ilk-turkce":
            _retire_old_turkce_topics(subject, {slug for slug, _name in topics})
    return created


_TURKCE_TOPIC_MOVE = {
    "ilk-tr-okuma": "ilk-tr-cok-anlam",
    "ilk-tr-dil": "ilk-tr-ses",
    "ilk-tr-yazim": "ilk-tr-noktalama",
}


def _retire_old_turkce_topics(subject: Subject, keep_slugs: set[str]) -> None:
    fallback = Topic.objects.filter(
        subject=subject, slug="ilk-tr-cok-anlam", is_active=True
    ).first()
    if fallback is None:
        return
    for topic in Topic.objects.filter(subject=subject).exclude(slug__in=keep_slugs):
        dest = Topic.objects.filter(
            subject=subject,
            slug=_TURKCE_TOPIC_MOVE.get(topic.slug, fallback.slug),
            is_active=True,
        ).first() or fallback
        topic.questions.update(topic=dest)
        topic.delete()
