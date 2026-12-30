"""İlkokul soru havuzu — KPSS müfredatından ayrı."""

from __future__ import annotations

from content.models import Question, Subject, Topic

from .grade3_bank import ILKOKUL3_SUBTOPICS, ensure_ilkokul3_curriculum

ILKOKUL_CURRICULUM = (
    (
        "ilk-turkce",
        "Türkçe",
        10,
        (
            ("ilk-tr-sozcuk-anlam", "Sözcükte ve Söz Öbeklerinde Anlam"),
            ("ilk-tr-cumle-anlam", "Cümlede Anlam ve İlişkiler"),
            ("ilk-tr-paragraf", "Paragrafta Anlam ve Metin Yapısı"),
            ("ilk-tr-gorsel-mantik", "Görsel Okuma ve Sözel Mantık"),
            ("ilk-tr-yazim-noktalama", "Yazım Kuralları ve Noktalama İşaretleri"),
        ),
    ),
    (
        "ilk-matematik",
        "Matematik",
        20,
        (
            ("ilk-mat-sayilar", "Doğal Sayılar"),
            ("ilk-mat-dort-islem", "Dört İşlem"),
            ("ilk-mat-kesir", "Kesirler"),
            ("ilk-mat-geometri", "Nesnelerin Geometrisi"),
            ("ilk-mat-olcme", "Ölçme"),
            ("ilk-mat-veri", "Veriye Dayalı Araştırma ve Olasılık"),
        ),
    ),
    (
        "ilk-fen",
        "Fen Bilimleri",
        30,
        (
            ("ilk-fen-bilim", "Bilime Yolculuk"),
            ("ilk-fen-besinlerimiz", "Sağlıklı Besleniyorum"),
            ("ilk-fen-yer-kabugu", "Dünya'mızı Keşfedelim"),
            ("ilk-fen-madde-ozellik", "Maddenin Değişimi"),
            ("ilk-fen-kuvvet", "Mıknatısı Keşfediyorum"),
            ("ilk-fen-elektrik", "Elektrik ve Enerji Kaynakları"),
            ("ilk-fen-aydinlatma-ses", "Işığı Tanıyalım"),
            ("ilk-fen-insan-cevre", "Sürdürülebilir Yaşam Alanları"),
        ),
    ),
    (
        "ilk-sosyal",
        "Sosyal Bilgiler",
        40,
        (
            ("ilk-sos-birlikte", "Birlikte Yaşamak"),
            ("ilk-sos-cografya", "Evimiz Dünya"),
            ("ilk-sos-milli", "Ortak Mirasımız"),
            ("ilk-sos-vatandas", "Yaşayan Demokrasimiz"),
            ("ilk-sos-ekonomi", "Hayatımızdaki Ekonomi"),
            ("ilk-sos-teknoloji", "Teknoloji ve Sosyal Bilimler"),
        ),
    ),
    (
        "ilk-din",
        "Din Kültürü",
        45,
        (
            ("ilk-din-gunluk", "Günlük Hayat ve Din"),
            ("ilk-din-inanc", "Allah Sevgisi"),
            ("ilk-din-peygamber", "Peygamberlerin Sevgisi"),
            ("ilk-din-ahlak", "Ahlaki Değerlerimiz"),
            ("ilk-din-haklar", "Haklar ve Sorumluluklar"),
        ),
    ),
    (
        "ilk-ingilizce",
        "İngilizce",
        50,
        (
            ("ilk-ing-school", "School Life"),
            ("ilk-ing-classroom", "Classroom Life"),
            ("ilk-ing-personal", "Personal Life"),
            ("ilk-ing-family", "Family Life"),
            ("ilk-ing-home", "Homes, Houses & The Neighbourhood"),
            ("ilk-ing-city", "Life in the City & The World"),
        ),
    ),
)


def ilkokul_seed_topic_slugs() -> set[str]:
    from .grade3_bank import ilkokul3_seed_topic_slugs

    return {
        slug for _a, _b, _c, topics in ILKOKUL_CURRICULUM for slug, _name in topics
    } | ilkokul3_seed_topic_slugs()


def bank_for_grade(grade) -> str:
    try:
        value = int(grade)
    except (TypeError, ValueError):
        value = 4
    return Subject.BANK_ILKOKUL3 if value == 3 else Subject.BANK_ILKOKUL


def grade_for_bank(bank: str) -> int:
    return 3 if bank == Subject.BANK_ILKOKUL3 else 4


def panel_grade(request, *, question=None, exam=None) -> int:
    if question is not None:
        subject = getattr(getattr(question, "topic", None), "subject", None)
        if subject is not None:
            return grade_for_bank(subject.content_bank)
    if exam is not None and getattr(exam, "pk", None):
        return 3 if int(getattr(exam, "grade", 4) or 4) == 3 else 4
    raw = ""
    if request is not None:
        raw = (request.GET.get("sinif") or request.POST.get("sinif") or "").strip()
    return 3 if raw == "3" else 4


def ensure_grade_curriculum(grade: int) -> int:
    if int(grade or 4) == 3:
        return ensure_ilkokul3_curriculum()
    return ensure_ilkokul_curriculum()


def _alts(*names: str) -> tuple[tuple[str, str], ...]:
    return tuple((name, name) for name in names)


# Karne analizinde kullanılan resmi alt konular ve eşleme ipuçları (konu slug → [(alt konu, açıklama/ipucu)]).
ILKOKUL_SUBTOPICS: dict[str, tuple[tuple[str, str], ...]] = {
    "ilk-tr-sozcuk-anlam": _alts(
        "Ses ve Hece Bilgisi",
        "Alfabetik Sıralama",
        "Gerçek, Mecaz ve Terim Anlam",
        "Eş Anlamlı, Zıt Anlamlı ve Eş Sesli Sözcükler",
        "Deyimler ve Atasözleri",
    ),
    "ilk-tr-cumle-anlam": _alts(
        "Neden-Sonuç, Amaç-Sonuç ve Koşul Cümleleri",
        "Öznel ve Nesnel Yargılar",
        "Karşılaştırma ve Benzetme Cümleleri",
        "Düşüncenin Yönünü Değiştiren İfadeler",
        "Söz Sanatları",
        "Yakın ve Eş Anlamlı Cümleler",
    ),
    "ilk-tr-paragraf": _alts(
        "Metnin Konusu, Ana Fikri ve Başlığı",
        "Metnin Ana Duygusu",
        "Metne Dayalı Soru-Cevap ve Yardımcı Düşünce",
        "Giriş, Gelişme ve Sonuç Bölümleri",
        "Olayların Oluş Sırası",
        "Akışı Bozan Cümle",
        "Paragrafta Sorun ve Çözüm Cümleleri",
        "Hikâye Unsurları (Olay, Yer, Zaman, Şahıs)",
    ),
    "ilk-tr-gorsel-mantik": _alts(
        "Görsel Yorumlama ve Betimleme",
        "Grafik, Tablo ve İnfografik Yorumlama",
        "Görselden Olay Öncesi/Sonrası Tahmini",
        "Sıralama ve Eşleştirme",
        "Kurallı Yönerge Takibi",
    ),
    "ilk-tr-yazim-noktalama": _alts(
        "Büyük Harflerin Kullanımı",
        "De, Ki ve Mi'nin Yazımı",
        "Noktalama İşaretleri",
    ),
    "ilk-mat-sayilar": _alts(
        "4, 5 ve 6 Basamaklı Doğal Sayılar",
        "Basamak Değeri, Çözümleme ve Örüntüler",
        "En Yakın Onluğa ve Yüzlüğe Yuvarlama",
        "Doğal Sayıları Sıralama ve Karşılaştırma",
    ),
    "ilk-mat-dort-islem": _alts(
        "Zihinden Toplama ve Çıkarma Stratejileri",
        "Doğal Sayılarla Toplama ve Çıkarma İşlemleri",
        "Çarpma ve Bölme Sonucunu Tahmin Etme",
        "10, 100 ve 1000 ile Kısa Yoldan Çarpma/Bölme",
        "Çarpma ve Bölmede Verilmeyen Terimi Bulma",
        "Dört İşlem Problemleri ve Problem Kurma",
        "Matematiksel İfadelerde Eşitlik Kavramı",
    ),
    "ilk-mat-kesir": _alts(
        "Basit, Bileşik ve Tam Sayılı Kesirler",
        "Birim Kesirler ve Kesirlerde Sıralama",
        "Bir Çokluğun Basit Kesir Kadarını Bulma",
        "Kesirlerle Toplama ve Çıkarma İşlemleri",
    ),
    "ilk-mat-geometri": _alts(
        "Üçgen, Kare ve Dikdörtgenin Özellikleri",
        "Açıları Ölçme ve Açı Çeşitleri",
        "Simetri Doğrusu ve Simetrik Şekiller",
        "Uzunluk ve Çevre Ölçme Problemleri",
    ),
    "ilk-mat-olcme": _alts(
        "Alan Ölçme",
        "Zaman Ölçme ve Dönüşümler",
        "Tartma (Gram, Kilogram, Ton)",
        "Sıvı Ölçme (Litre, Mililitre)",
    ),
    "ilk-mat-veri": _alts(
        "Sütun Grafiği ve Tablo Yorumlama",
        "Kesin, Olası ve İmkânsız Olaylar",
    ),
    "ilk-fen-bilim": _alts(
        "Bilimsel Süreç ve Sorgulama",
        "Bilimsel Bilginin Güvenilirliği",
    ),
    "ilk-fen-besinlerimiz": (
        ("Besin İçerikleri ve Görevleri", "besin besinler karbonhidrat protein yağ vitamin su mineral enerji yapıcı onarıcı düzenleyici"),
        ("Dengeli Beslenme ve Besin İsrafı", "dengeli beslenme sağlıklı yaşam obezite besin israfı öğün taze paketli"),
        ("Zararlı Alışkanlıklardan Korunma", "alkol sigara tütün zararlı alışkanlık pasif içici sağlık"),
    ),
    "ilk-fen-yer-kabugu": (
        ("Dünya'nın Şekli ve Katmanları", "dünya şekli katman yer kabuğu manto çekirdek"),
        ("Dünya'nın Dönme ve Dolanma Hareketleri", "dönme hareketi gece gündüz dolanma hareketi mevsim mevsimler yıl dünya güneş"),
        ("Kayaçlar, Madenler ve Fosiller", "kayaç kayaçlar mineral mineraller maden madenler fosil fosiller yer kabuğu"),
    ),
    "ilk-fen-madde-ozellik": (
        ("Maddeyi Niteleyen Özellikler", "suda yüzme batma suyu emme emmeme mıknatısla çekilme sünger plastik tahta metal"),
        ("Kütle ve Hacim Ölçme", "kütle hacim gram kilogram mililitre litre terazi dereceli silindir dara brüt net"),
        ("Maddenin Katı, Sıvı ve Gaz Hâlleri", "katı sıvı gaz hâl halleri"),
        ("Isı Etkisiyle Hal Değişimi", "ısınma soğuma hâl değişimi erime donma buharlaşma yoğuşma ısı sıcaklık termometre"),
        ("Saf Madde ve Karışımları Ayırma", "saf madde karışım karışımlar ayırma eleme süzme mıknatısla ayırma elek süzgeç"),
    ),
    "ilk-fen-kuvvet": (
        ("Kuvvetin Cisimler Üzerindeki Etkileri", "kuvvet hızlandırma yavaşlatma durdurma yön değiştirme şekil değiştirme itme çekme esnek"),
        ("Mıknatısın Kutupları ve İtme-Çekme Kuvveti", "mıknatıs mıknatıslar kutup kutuplar kuzey güney n-s itme çekme demir nikel kobalt pusula"),
        ("Mıknatısın Etki Alanı ve Kullanım Alanları", "mıknatıs etki alanı kullanım pusula"),
    ),
    "ilk-fen-elektrik": (
        ("Basit Elektrik Devresi Elemanları", "basit elektrik devresi pil ampul duy anahtar bağlantı kablosu pil yatağı devre ışık verme"),
        ("Devre Hataları ve Ampul Parlaklığı", "devre hata ampul parlaklık açık kapalı"),
        ("Yenilenebilir ve Yenilenemez Enerji Kaynakları", "yenilenebilir yenilenemez enerji kaynak güneş rüzgar kömür petrol"),
    ),
    "ilk-fen-aydinlatma-ses": (
        ("Aydınlatma Teknolojilerinin Gelişimi", "aydınlatma meşale kandil mum gaz lambası ampul led floresan"),
        ("Uygun Aydınlatma ve Işık Kirliliği", "uygun aydınlatma ışık kirliliği"),
        ("Işık ve Ses Kirliliği", "ses kirliliği gürültü ışık kirliliği megafon mikrofon hoparlör"),
    ),
    "ilk-fen-insan-cevre": (
        ("Kaynakların Tasarruflu Kullanımı", "bilinçli tüketici kaynak tasarruf elektrik su besin israf"),
        ("Geri Dönüşüm ve Çevre Bilinci", "geri dönüşüm atık çevre bilinç"),
    ),
    "ilk-sos-birlikte": _alts(
        "Kimlik Belgesi ve Kronoloji",
        "İlgi, Yetenek ve Empati",
        "Bireysel Farklılıklara Saygı",
    ),
    "ilk-sos-cografya": _alts(
        "Yön Bulma, Harita ve Kroki Okuma",
        "Doğal ve Beşerî Unsurlar",
        "İklim ve Yer Şekillerinin İnsan Yaşamına Etkisi",
        "Ülkemiz, Komşularımız ve Dünya Kültürleri",
        "Hava Olayları ve Doğal Afet Bilinci",
    ),
    "ilk-sos-milli": _alts(
        "Aile Tarihi ve Millî Kültür Öğeleri",
        "Kültürel Mekânlar ve Toplumsal Dayanışma",
        "Geleneksel Çocuk Oyunları",
        "Millî Mücadele Kahramanları ve Olayları",
    ),
    "ilk-sos-vatandas": _alts(
        "Çocuk Hakları",
        "Sorumluluk Bilinci",
        "Okul İçi Demokratik Katılım",
    ),
    "ilk-sos-ekonomi": _alts(
        "İstek, İhtiyaç ve Bütçe Planlama",
        "Üretim, Dağıtım ve Tüketim Ağı",
        "Bilinçli Tüketici Hakları ve Tasarruf",
    ),
    "ilk-sos-teknoloji": _alts(
        "Teknolojik Ürünlerin Gelişimi",
        "Mucitler ve İhtiyaç Odaklı Tasarım",
        "Teknolojinin Güvenli Kullanımı",
    ),
    "ilk-ing-school": _alts(
        "Selamlaşma ve Tanışma",
        "Ülkeler ve Milliyetler",
        "Okul Bölümleri ve Kuralları",
    ),
    "ilk-ing-classroom": _alts(
        "Sınıf İçi Yönergeler",
        "Sınıf Eşyaları ve Sayılar",
        "Ders Programı, Günler ve Saatler",
    ),
    "ilk-ing-personal": _alts(
        "Dış Görünüş ve Kişilik",
        "Kıyafetler ve Hava Durumu",
        "Hobiler ve Yetenekler",
    ),
    "ilk-ing-family": _alts(
        "Aile Bireyleri ve Meslekler",
        "Günlük Rutinler",
        "Sevilen ve Sevilmeyen Aktiviteler",
    ),
    "ilk-ing-home": _alts(
        "Evin Bölümleri ve Eşyalar",
        "Yer-Yön Edatları",
        "Mahalle ve Yön Tarifi",
    ),
    "ilk-ing-city": _alts(
        "Şehirdeki Yerler ve Ulaşım",
        "Yiyecek, İçecek ve Sipariş",
        "Doğa, Hayvanlar ve Çevre",
    ),
    "ilk-din-gunluk": _alts(
        "Günlük Konuşmalardaki Dinî İfadeler",
        "Maddi ve Manevi Temizlik",
        "Helal ve Sağlıklı Beslenme",
        "Sübhaneke Duası ve Anlamı",
    ),
    "ilk-din-inanc": _alts(
        "Allah'ın Varlığı, Birliği ve Güzel İsimleri",
        "İmanın Şartları (İman Esasları)",
        "İslam'ın Şartları (Temel İbadetler)",
        "Dua Bilinci ve Allah Sevgisi",
        "Kelime-i Tevhit, Kelime-i Şehadet ve Amentü Duası",
    ),
    "ilk-din-peygamber": _alts(
        "Hz. Muhammed'in Hayatı ve Ailesi",
        "Peygamberlerin Çocuk ve Çevre Sevgisi",
        "Peygamberlerin Çalışkanlığı ve Örnek Ahlakı",
        "Peygamberimizin Hayatındaki Önemli Olaylar (İsra ve Miraç)",
        "Salli ve Barik Duaları ve Anlamları",
    ),
    "ilk-din-ahlak": _alts(
        "Adaletli Davranma Bilinci",
        "Sabır ve Yardımseverlik Değerleri",
        "Dürüstlük, Güvenilirlik ve Hoşgörü",
        "Fatiha Suresi ve Anlamı",
    ),
    "ilk-din-haklar": _alts(
        "Kişisel Haklar, Saygı ve Mahremiyet",
        "Allah'a ve İnsanlara Karşı Sorumluluklarımız",
        "Kur'an-ı Kerim'in İç Düzeni (Ayet, Sure, Cüz)",
        "Kur'an-ı Kerim'in İndirilme Süreci",
        "Rabbena Duaları ve Anlamları",
    ),
}


def subtopics_for_topic_slug(topic_slug: str) -> list[str]:
    return [name for name, _hint in subtopic_hint_entries(topic_slug)]


def subtopic_hint_entries(topic_slug: str) -> tuple[tuple[str, str], ...]:
    slug = (topic_slug or "").strip()
    if slug in ILKOKUL3_SUBTOPICS:
        return ILKOKUL3_SUBTOPICS[slug]
    return ILKOKUL_SUBTOPICS.get(slug, ())


_TR_FOLD = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def _fold_tr(text: str) -> str:
    return (text or "").strip().lower().translate(_TR_FOLD)


def classify_ilkokul_subtopic(topic_slug: str, text: str) -> str:
    """Konunun tanımlı alt konuları içinden metne en yakın karne alt konusunu seçer."""
    entries = subtopic_hint_entries(topic_slug)
    if not entries:
        return ""
    if len(entries) == 1:
        return entries[0][0]
    folded = _fold_tr(text)
    compact = folded.replace(" ", "")
    if not compact:
        return ""
    best_name = ""
    best_score = 0
    for name, hints in entries:
        score = 0
        nf = _fold_tr(name).replace(" ", "")
        if len(nf) >= 4 and nf in compact:
            score += 12
        for raw_token in f"{name} {hints}".split():
            tok = _fold_tr(raw_token).strip(",.;:()/-")
            if len(tok) >= 3 and tok in folded:
                score += 4 if len(tok) >= 5 else 2
        if score > best_score:
            best_score = score
            best_name = name
    return best_name


def ilkokul_subjects(grade: int = 4):
    bank = bank_for_grade(grade)
    return Subject.objects.filter(is_active=True, content_bank=bank).order_by(
        "sort_order", "name"
    )


def ilkokul_questions(grade: int = 4):
    return Question.objects.filter(
        topic__subject__content_bank=bank_for_grade(grade)
    ).select_related("topic", "topic__subject")


def ensure_ilkokul_curriculum() -> int:
    """Yoksa 4. sınıf ders/konu iskeletini oluşturur. KPSS slug’larına dokunmaz.

    Panelden eklenen konular ve kaydedilen konu adları korunur.
    """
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
            elif topic.is_active:
                fields = []
                previous = _PREVIOUS_TOPIC_NAMES.get(t_slug)
                if previous and topic.name == previous and topic.name != t_name:
                    topic.name = t_name
                    fields.append("name")
                if topic.sort_order != t_i:
                    topic.sort_order = t_i
                    fields.append("sort_order")
                if fields:
                    topic.save(update_fields=fields)
        if subject.slug == "ilk-turkce":
            _retire_old_turkce_topics(subject, {slug for slug, _name in topics})
        elif subject.slug == "ilk-fen":
            _retire_old_fen_topics(subject)
    _migrate_previous_curriculum()
    return created


_PREVIOUS_TOPIC_NAMES = {
    "ilk-mat-sayilar": "Doğal sayılar",
    "ilk-mat-kesir": "Kesirlerle işlemler",
    "ilk-mat-geometri": "Geometri",
    "ilk-fen-yer-kabugu": "Yer Kabuğu ve Dünya'mızın Hareketleri",
    "ilk-fen-besinlerimiz": "Besinlerimiz",
    "ilk-fen-kuvvet": "Kuvvetin Etkileri",
    "ilk-fen-madde-ozellik": "Maddenin Özellikleri",
    "ilk-fen-aydinlatma-ses": "Aydınlatma ve Ses Teknolojileri",
    "ilk-fen-insan-cevre": "İnsan ve Çevre",
    "ilk-fen-elektrik": "Basit Elektrik Devreleri",
    "ilk-sos-milli": "Millî mücadele",
    "ilk-sos-cografya": "Yaşadığımız yer",
    "ilk-sos-vatandas": "Vatandaşlık",
    "ilk-din-inanc": "İnanç",
    "ilk-din-peygamber": "Hz. Muhammed",
    "ilk-din-ahlak": "Ahlak",
}

_TOPIC_MOVE: dict[str, tuple[str, str]] = {
    "ilk-tr-gercek-mecaz": ("ilk-tr-sozcuk-anlam", "Gerçek, Mecaz ve Terim Anlam"),
    "ilk-tr-cok-anlam": ("ilk-tr-sozcuk-anlam", "Eş Anlamlı, Zıt Anlamlı ve Eş Sesli Sözcükler"),
    "ilk-tr-atasozu": ("ilk-tr-sozcuk-anlam", "Deyimler ve Atasözleri"),
    "ilk-tr-ses": ("ilk-tr-sozcuk-anlam", "Ses ve Hece Bilgisi"),
    "ilk-tr-okuma": ("ilk-tr-sozcuk-anlam", "Eş Anlamlı, Zıt Anlamlı ve Eş Sesli Sözcükler"),
    "ilk-tr-dil": ("ilk-tr-sozcuk-anlam", "Ses ve Hece Bilgisi"),
    "ilk-tr-amac-neden": ("ilk-tr-cumle-anlam", "Neden-Sonuç, Amaç-Sonuç ve Koşul Cümleleri"),
    "ilk-tr-oznel-nesnel": ("ilk-tr-cumle-anlam", "Öznel ve Nesnel Yargılar"),
    "ilk-tr-ana-dusunce": ("ilk-tr-paragraf", "Metnin Konusu, Ana Fikri ve Başlığı"),
    "ilk-tr-akis": ("ilk-tr-paragraf", "Akışı Bozan Cümle"),
    "ilk-tr-metinler-arasi": ("ilk-tr-paragraf", "Metne Dayalı Soru-Cevap ve Yardımcı Düşünce"),
    "ilk-tr-grafik": ("ilk-tr-gorsel-mantik", "Grafik, Tablo ve İnfografik Yorumlama"),
    "ilk-tr-sozel-mantik": ("ilk-tr-gorsel-mantik", "Sıralama ve Eşleştirme"),
    "ilk-tr-gorsel-sifre": ("ilk-tr-gorsel-mantik", "Görsel Yorumlama ve Betimleme"),
    "ilk-tr-yazim-kurallari": ("ilk-tr-yazim-noktalama", "Büyük Harflerin Kullanımı"),
    "ilk-tr-de-ki": ("ilk-tr-yazim-noktalama", "De, Ki ve Mi'nin Yazımı"),
    "ilk-tr-noktalama": ("ilk-tr-yazim-noktalama", "Noktalama İşaretleri"),
    "ilk-tr-yazim": ("ilk-tr-yazim-noktalama", "Noktalama İşaretleri"),
    "ilk-fen-madde": ("ilk-fen-madde-ozellik", "Maddeyi Niteleyen Özellikler"),
    "ilk-fen-canli": ("ilk-fen-besinlerimiz", "Besin İçerikleri ve Görevleri"),
    "ilk-fen-dunya": ("ilk-fen-yer-kabugu", "Dünya'nın Dönme ve Dolanma Hareketleri"),
    "ilk-din-ibadet": ("ilk-din-inanc", "İslam'ın Şartları (Temel İbadetler)"),
    "ilk-ing-kelime": ("ilk-ing-school", "Selamlaşma ve Tanışma"),
    "ilk-ing-okuma": ("ilk-ing-personal", "Dış Görünüş ve Kişilik"),
}

_SUBTOPIC_MOVE = {
    "Gerçek ve Mecaz Anlamlı Sözcükler": "Gerçek, Mecaz ve Terim Anlam",
    "Sözcükte Çok Anlamlılık": "Eş Anlamlı, Zıt Anlamlı ve Eş Sesli Sözcükler",
    "Okuma": "Eş Anlamlı, Zıt Anlamlı ve Eş Sesli Sözcükler",
    "Atasözleri ve Deyimler (Metin Yorumlama)": "Deyimler ve Atasözleri",
    "Amaç-Sonuç ve Neden-Sonuç Cümleleri": "Neden-Sonuç, Amaç-Sonuç ve Koşul Cümleleri",
    "Öznel ve Nesnel Yargılar": "Öznel ve Nesnel Yargılar",
    "Paragrafta Ana Düşünce": "Metnin Konusu, Ana Fikri ve Başlığı",
    "Paragrafta Anlam Bütünlüğü (Akışı Bozan Cümle)": "Akışı Bozan Cümle",
    "Metinler Arası Karşılaştırma ve Çıkarım": "Metne Dayalı Soru-Cevap ve Yardımcı Düşünce",
    "Grafik ve Tablo Okuma": "Grafik, Tablo ve İnfografik Yorumlama",
    "Sözel Mantık ve Sıralama": "Sıralama ve Eşleştirme",
    "Görsel Şifre ve Akıl Yürütme": "Görsel Yorumlama ve Betimleme",
    "Yazım Kuralları (Özel İsimlerin Yazımı)": "Büyük Harflerin Kullanımı",
    'Bağlaç ve Ek Olan "de / ki"nin Yazımı': "De, Ki ve Mi'nin Yazımı",
    "Noktalama İşaretleri": "Noktalama İşaretleri",
    "Ses Bilgisi (Ünlü Düşmesi / Ünsüz Yumuşaması)": "Ses ve Hece Bilgisi",
    "Yer Kabuğunun Yapısı": "Kayaçlar, Madenler ve Fosiller",
    "Dünya'mızın Hareketleri": "Dünya'nın Dönme ve Dolanma Hareketleri",
    "Besinler ve Özellikleri": "Besin İçerikleri ve Görevleri",
    "Dengeli Beslenme": "Dengeli Beslenme ve Besin İsrafı",
    "Zararlı Alışkanlıklar": "Zararlı Alışkanlıklardan Korunma",
    "Kuvvetin Cisimler Üzerindeki Etkileri": "Kuvvetin Cisimler Üzerindeki Etkileri",
    "Mıknatısların Uyguladığı Kuvvet": "Mıknatısın Kutupları ve İtme-Çekme Kuvveti",
    "Maddeyi Niteleyen Özellikler": "Maddeyi Niteleyen Özellikler",
    "Maddenin Ölçülebilir Özellikleri": "Kütle ve Hacim Ölçme",
    "Maddenin Hâlleri ve Isı Etkisi": "Maddenin Katı, Sıvı ve Gaz Hâlleri",
    "Saf Madde ve Karışım": "Saf Madde ve Karışımları Ayırma",
    "Aydınlatma Teknolojileri": "Aydınlatma Teknolojilerinin Gelişimi",
    "Ses Teknolojileri": "Işık ve Ses Kirliliği",
    "Bilinçli Tüketici": "Kaynakların Tasarruflu Kullanımı",
    "Basit Elektrik Devresi Elemanları": "Basit Elektrik Devresi Elemanları",
}

_OLD_MAT_SUBTOPICS = {
    "Doğal sayılar",
    "Kesirlerle işlemler",
    "Geometri",
    "Ölçme",
}

_TURKCE_TOPIC_MOVE = {
    old: dest for old, (dest, _sub) in _TOPIC_MOVE.items() if old.startswith("ilk-tr-")
}

_FEN_TOPIC_MOVE = {
    "ilk-fen-madde": "ilk-fen-madde-ozellik",
    "ilk-fen-canli": "ilk-fen-besinlerimiz",
    "ilk-fen-dunya": "ilk-fen-yer-kabugu",
}


def _move_topic_questions(old: Topic, dest: Topic, default_sub: str) -> None:
    for question in old.questions.all():
        question.topic = dest
        current = (question.subtopic or "").strip()
        if current in _SUBTOPIC_MOVE:
            question.subtopic = _SUBTOPIC_MOVE[current]
        elif not current or current == old.name:
            question.subtopic = default_sub
        question.save(update_fields=["topic", "subtopic"])


def _migrate_previous_curriculum() -> None:
    """Eski kaba konuları v6 müfredatına taşır; özel konu ve kullanıcı adı korunur."""
    for old_slug, (new_slug, default_sub) in _TOPIC_MOVE.items():
        old = (
            Topic.objects.filter(
                slug=old_slug,
                subject__content_bank=Subject.BANK_ILKOKUL,
            )
            .select_related("subject")
            .first()
        )
        if old is None:
            continue
        dest = Topic.objects.filter(
            subject=old.subject, slug=new_slug, is_active=True
        ).first()
        if dest is None:
            continue
        _move_topic_questions(old, dest, default_sub)
        old.delete()
    _remap_old_subtopics()
    _rehome_old_math_questions()
    _repair_invalid_subtopics()


def _remap_old_subtopics() -> None:
    """Eski alt konu adını yalnızca yeni ad o konunun listesindeyse yazar."""
    questions = Question.objects.filter(
        topic__subject__content_bank=Subject.BANK_ILKOKUL,
        subtopic__in=list(_SUBTOPIC_MOVE),
    ).select_related("topic")
    for question in questions:
        current = (question.subtopic or "").strip()
        mapped = _SUBTOPIC_MOVE.get(current)
        if not mapped or mapped == current or not question.topic:
            continue
        if mapped in subtopics_for_topic_slug(question.topic.slug):
            question.subtopic = mapped
            question.save(update_fields=["subtopic"])


def _repair_invalid_subtopics() -> None:
    """Konunun tablosunda olmayan alt konuyu aynı konunun v6 alt konusuna çeker."""
    questions = Question.objects.filter(
        topic__subject__content_bank=Subject.BANK_ILKOKUL,
    ).exclude(subtopic="").select_related("topic")
    for question in questions:
        if not question.topic:
            continue
        allowed = subtopics_for_topic_slug(question.topic.slug)
        current = (question.subtopic or "").strip()
        if not allowed or current in allowed or current == (question.topic.name or "").strip():
            continue
        picked = classify_ilkokul_subtopic(
            question.topic.slug,
            " ".join([question.stem or "", question.solution or ""]),
        )
        question.subtopic = picked if picked in allowed else allowed[0]
        question.save(update_fields=["subtopic"])


def _rehome_old_math_questions() -> None:
    questions = Question.objects.filter(
        topic__subject__slug="ilk-matematik",
        topic__subject__content_bank=Subject.BANK_ILKOKUL,
        subtopic__in=_OLD_MAT_SUBTOPICS,
    ).select_related("topic")
    for question in questions:
        allowed = subtopics_for_topic_slug(question.topic.slug)
        picked = classify_ilkokul_subtopic(
            question.topic.slug,
            " ".join([question.stem or "", question.solution or ""]),
        )
        question.subtopic = picked or (allowed[0] if allowed else question.topic.name)
        question.save(update_fields=["subtopic"])


def _retire_old_turkce_topics(subject: Subject, keep_slugs: set[str]) -> None:
    fallback = Topic.objects.filter(
        subject=subject, slug="ilk-tr-sozcuk-anlam", is_active=True
    ).first()
    if fallback is None:
        return
    for topic in Topic.objects.filter(subject=subject).exclude(slug__in=keep_slugs):
        if not topic.slug.startswith("ilk-tr-"):
            continue
        dest_slug = _TURKCE_TOPIC_MOVE.get(topic.slug, fallback.slug)
        dest = Topic.objects.filter(
            subject=subject,
            slug=dest_slug,
            is_active=True,
        ).first() or fallback
        default_sub = _TOPIC_MOVE.get(topic.slug, ("", dest.name))[1]
        _move_topic_questions(topic, dest, default_sub)
        topic.delete()


def _retire_old_fen_topics(subject: Subject) -> None:
    fallback = Topic.objects.filter(
        subject=subject, slug="ilk-fen-madde-ozellik", is_active=True
    ).first()
    if fallback is None:
        return
    for old_slug, new_slug in _FEN_TOPIC_MOVE.items():
        topic = Topic.objects.filter(subject=subject, slug=old_slug).first()
        if topic is None:
            continue
        dest = Topic.objects.filter(
            subject=subject, slug=new_slug, is_active=True
        ).first() or fallback
        default_sub = _TOPIC_MOVE.get(old_slug, ("", dest.name))[1]
        _move_topic_questions(topic, dest, default_sub)
        topic.delete()
