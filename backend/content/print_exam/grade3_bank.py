"""3. sınıf Maarif müfredatı — 4. sınıf ilkokul bankasından ayrı."""

from __future__ import annotations

from content.models import Subject, Topic

# (ders slug, ad, sıra, ((konu slug, konu adı), ...))
ILKOKUL3_CURRICULUM = (
    (
        "ilk3-turkce",
        "Türkçe",
        10,
        (
            ("ilk3-tr-sozcuk", "Sözcükte Anlam"),
            ("ilk3-tr-cumle", "Cümlede Anlam"),
            ("ilk3-tr-paragraf", "Paragrafta Anlam ve Metin"),
            ("ilk3-tr-gorsel", "Görsel Okuma ve Mantık"),
            ("ilk3-tr-yazim", "Yazım ve Noktalama"),
        ),
    ),
    (
        "ilk3-matematik",
        "Matematik",
        20,
        (
            ("ilk3-mat-sayilar", "Doğal Sayılar"),
            ("ilk3-mat-kesir-olcu", "Kesirler ve Ölçü Birimleri"),
            ("ilk3-mat-dort-islem", "Dört İşlem"),
            ("ilk3-mat-geometri", "Nesnelerin Geometrisi"),
            ("ilk3-mat-simetri", "Simetri ve Uzamsal İlişkiler"),
            ("ilk3-mat-veri", "Veriye Dayalı Araştırma"),
        ),
    ),
    (
        "ilk3-fen",
        "Fen Bilimleri",
        30,
        (
            ("ilk3-fen-bilim", "Bilimsel Keşif Yolculuğu"),
            ("ilk3-fen-canlilar", "Canlılar Dünyasına Yolculuk"),
            ("ilk3-fen-yer", "Yer Bilimciler İş Başında"),
            ("ilk3-fen-madde", "Maddeyi Tanıyalım, Karıştırıp Ayıralım"),
            ("ilk3-fen-hareket", "Hareketi Keşfediyorum"),
            ("ilk3-fen-elektrik", "Yaşamımızı Kolaylaştıran Elektrik"),
            ("ilk3-fen-toprak", "Toprağı Tanıyorum, Tarımı Keşfediyorum"),
            ("ilk3-fen-yasam", "Canlıların Yaşam Alanlarına Yolculuk"),
        ),
    ),
    (
        "ilk3-hayat",
        "Hayat Bilgisi",
        40,
        (
            ("ilk3-hayat-okul", "Ben ve Okulum"),
            ("ilk3-hayat-saglik", "Sağlığım ve Güvenliğim"),
            ("ilk3-hayat-aile", "Ailem ve Toplum"),
            ("ilk3-hayat-ulke", "Yaşadığım Yer ve Ülkem"),
            ("ilk3-hayat-cevre", "Doğa ve Çevre"),
            ("ilk3-hayat-bilim", "Bilim, Teknoloji ve Sanat"),
        ),
    ),
    (
        "ilk3-ingilizce",
        "İngilizce",
        50,
        (
            ("ilk3-ing-school", "School Life"),
            ("ilk3-ing-classroom", "Classroom Life"),
            ("ilk3-ing-personal", "Personal Life"),
            ("ilk3-ing-family", "Family Life"),
            ("ilk3-ing-homes", "Homes, Houses & The Neighbourhood"),
            ("ilk3-ing-city", "Life in the City & The World"),
        ),
    ),
)


def _alts(*names: str) -> tuple[tuple[str, str], ...]:
    return tuple((name, name) for name in names)


ILKOKUL3_SUBTOPICS: dict[str, tuple[tuple[str, str], ...]] = {
    "ilk3-tr-sozcuk": _alts(
        "Harf, Hece ve Sözlük Sırası",
        "Gerçek ve Mecaz Anlam",
        "Eş Anlamlı, Zıt Anlamlı ve Eş Sesli Sözcükler",
        "Deyimler ve Atasözleri",
        "Varlıkların Özelliklerini Bildiren Sözcükler (Ön Ad)",
        "Adın Yerine Kullanılan Sözcükler (Adıl)",
        "İş, Oluş ve Hareket Bildiren Sözcükler (Eylem)",
    ),
    "ilk3-tr-cumle": _alts(
        "Anlamlı ve Kurallı Cümle Oluşturma",
        "Neden-Sonuç İlişkisi Kuran Cümleler",
        "Karşılaştırma ve Benzetme Cümleleri",
        "Hayalî ve Gerçek Unsurlar",
        "Duygusal ve Abartılı İfadeler",
    ),
    "ilk3-tr-paragraf": _alts(
        "Metnin Konusu ve Başlığı",
        "Metnin Ana Fikri ve Ana Duygusu",
        "5N1K Soruları ve Metin Anlama",
        "Olayların Oluş Sırası",
        "Hikâye Unsurları (Olay, Yer, Zaman, Kişi)",
        "Şiir Bilgisi (Dize, Kıta ve Şiirin Ana Duygusu)",
    ),
    "ilk3-tr-gorsel": _alts(
        "Görsel Yorumlama ve Afiş/Levha Okuma",
        "Tablo ve Grafik Yorumlama",
        "Yönerge Takibi ve Sözel Mantık",
    ),
    "ilk3-tr-yazim": _alts(
        "Büyük Harflerin Kullanımı ve Özel Adlar",
        "Noktalama İşaretleri (Nokta, Virgül, Soru, Ünlem, Kesme)",
        "Soru Eki 'mi' ve 'de/ki' Yazımı",
        "Satır Sonuna Sığmayan Sözcükler ve Yazımı Karıştırılan Sözcükler",
    ),
    "ilk3-mat-sayilar": _alts(
        "1000'e Kadar Doğal Sayılar ve Basamak Değeri",
        "En Yakın Onluğa ve Yüzlüğe Yuvarlama",
        "Doğal Sayıları Karşılaştırma ve Sıralama",
        "İleriye ve Geriye Ritmik Sayma ve Örüntüler",
        "Tek ve Çift Doğal Sayılar ile Çokluk Tahmini",
    ),
    "ilk3-mat-kesir-olcu": _alts(
        "Bütün, Yarım, Çeyrek ve Birim Kesirler",
        "Pay ve Payda İlişkisi",
        "Zamanı Okuma ve Zaman Ölçü Birimleri",
        "Uzunluk (cm, m, km) ve Kütle (g, kg, ton) Ölçü Birimleri",
        "Paralarımız ve Değer İlişkileri",
    ),
    "ilk3-mat-dort-islem": _alts(
        "Toplama ve Çıkarma İşlemleri, Tahmin ve Zihinden İşlem",
        "Çarpma İşlemi ve Kısa Yoldan Çarpma",
        "Bölme İşlemi ve Kalan Yorumlama",
        "Dört İşlem Problemleri ve Yönergeler",
    ),
    "ilk3-mat-geometri": _alts(
        "Geometrik Cisimlerin Özellikleri (Köşe, Yüz, Ayrıt)",
        "Geometrik Şekillerin Sınıflandırılması ve Çizimi",
        "Çevre Uzunluğunu Ölçme ve Tahmin Etme",
        "Sıvı Miktarını (Litre) Ölçme ve Tahmin Etme",
    ),
    "ilk3-mat-simetri": _alts(
        "Simetri Doğrusu ve Simetrik Şekilleri Tamamlama",
        "Simetri ve Kodlama Stratejileri",
    ),
    "ilk3-mat-veri": _alts(
        "Çetele ve Sıklık Tablosu Oluşturma",
        "Nesne, Şekil ve Nokta Grafiği Yorumlama",
    ),
    "ilk3-fen-bilim": _alts(
        "Bilimsel Bilgiye Ulaşma ve Bilim İnsanları",
        "Bilimsel Gözlem, Deney ve Güvenlik",
    ),
    "ilk3-fen-canlilar": _alts(
        "Canlıların Sınıflandırılması (Bitki, Hayvan, Mantar, Mikroskobik Canlı)",
        "Canlıların Yaşam Döngüleri ve Ortak Özellikleri",
    ),
    "ilk3-fen-yer": _alts(
        "Kayaçlar, Madenler ve Mineraller",
        "Fosil Oluşumu ve Paleontoloji",
    ),
    "ilk3-fen-madde": _alts(
        "Maddenin Katı, Sıvı ve Gaz Hâlleri",
        "Maddeyi Niteleyen Özellikler",
        "Karışımları Ayırma Yöntemleri",
    ),
    "ilk3-fen-hareket": _alts(
        "Varlıkların Hareket Özellikleri",
        "İtme ve Çekme Kuvveti",
    ),
    "ilk3-fen-elektrik": _alts(
        "Elektrikli Araç Gereçler ve Elektrik Kaynakları",
        "Elektriğin Güvenli Kullanımı",
    ),
    "ilk3-fen-toprak": _alts(
        "Toprağın Oluşumu ve Yapısı",
        "Bitki Yetiştirme ve Tarımın Önemi",
    ),
    "ilk3-fen-yasam": _alts(
        "Yaşam Alanlarının Özellikleri ve Canlı Çeşitliliği",
        "Doğal Yaşam Alanlarının Korunması",
    ),
    "ilk3-hayat-okul": _alts(
        "Güçlü ve Gelişime Açık Yönlerimiz",
        "Okuldaki Hak ve Sorumluluklarımız, Çocuk Hakları",
        "Okul Kaynaklarını Tasarruflu Kullanma ve Meslekler",
    ),
    "ilk3-hayat-saglik": _alts(
        "Kişisel Bakım ve Dengeli Beslenme",
        "Güvenlik Kuralları ve Acil Durumlar",
        "Trafik Kuralları ve Trafik İşaretleri",
    ),
    "ilk3-hayat-aile": _alts(
        "Aile İçi İletişim, Yardımlaşma ve Komşuluk",
        "Evdeki Görev ve Sorumluluklarımız",
        "İstek-İhtiyaç, Bütçe Planlama ve Bilinçli Tüketim",
    ),
    "ilk3-hayat-ulke": _alts(
        "Yönetim Birimleri (Muhtar, Kaymakam, Vali, Belediye)",
        "Tarihî Mekânlar, Doğal Güzellikler ve Ortak Alanlar",
        "Atatürk'ün Kişilik Özellikleri ve Millî Bayramlar",
    ),
    "ilk3-hayat-cevre": _alts(
        "Doğadaki Varlıkların Yaşam İçin Önemi",
        "Yön Bulma ve Kroki Çizme/Okuma",
        "Doğal Afetlere Karşı Hazırlık ve Sürdürülebilirlik",
    ),
    "ilk3-hayat-bilim": _alts(
        "Teknolojik Ürünlerin Günlük Yaşama Etkileri",
        "Teknolojik Araçları Güvenli Kullanma ve Sanat",
    ),
    "ilk3-ing-school": _alts(
        "Okulda Selamlaşma ve Tanışma",
        "Okuldaki Kişiler, Bölümler ve Millî Bayramlar",
    ),
    "ilk3-ing-classroom": _alts(
        "Sınıf Eşyaları ve Renkler",
        "Sayılar (1-20) ve Sınıf İçi Yönergeler",
    ),
    "ilk3-ing-personal": _alts(
        "Dış Görünüş ve Duygular",
        "Kıyafetler ve Mevsimler",
    ),
    "ilk3-ing-family": _alts(
        "Aile Bireyleri ve Yaşları",
        "Günlük Rutinler, Hobiler ve Yetenekler",
    ),
    "ilk3-ing-homes": _alts(
        "Kırsal Yaşam ve Çiftlik Evleri",
        "Çiftlik Hayvanları ve Çiftlikteki İşler",
    ),
    "ilk3-ing-city": _alts(
        "Yiyecekler ve Öğünler (Sabah, Öğle, Akşam)",
        "Dışarıda Yemek ve Sipariş Verme",
    ),
}


def ilkokul3_seed_topic_slugs() -> set[str]:
    return {
        slug
        for _a, _b, _c, topics in ILKOKUL3_CURRICULUM
        for slug, _name in topics
    }


def ensure_ilkokul3_curriculum() -> int:
    """Yoksa 3. sınıf ders/konu iskeletini oluşturur. 4. sınıf slug’larına dokunmaz."""
    created = 0
    for slug, name, order, topics in ILKOKUL3_CURRICULUM:
        subject, was = Subject.objects.get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "sort_order": order,
                "is_active": True,
                "content_bank": Subject.BANK_ILKOKUL3,
            },
        )
        if was:
            created += 1
        elif subject.content_bank != Subject.BANK_ILKOKUL3:
            subject.content_bank = Subject.BANK_ILKOKUL3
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
            elif topic.is_active and topic.sort_order != t_i:
                topic.sort_order = t_i
                topic.save(update_fields=["sort_order"])
    return created
