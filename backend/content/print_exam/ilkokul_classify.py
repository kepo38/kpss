"""İlkokul Telegram sorusunda ders ve konu seçimi.

Kısa ve genel sözcükler (dört, sınıf, okul, kuzey) tek başına ders seçmez.
Eşleşme kelime sınırında yapılır; bitişik metin içinde aranmaz.
"""

from __future__ import annotations

import re

from content.models import Subject, Topic

from .bank import ensure_ilkokul_curriculum, subtopic_hint_entries

_TR_FOLD = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")

# Genel sözcükler konu adı veya alt konu ipucunda geçse de puan üretmez.
_STOP = {
    "olan",
    "icin",
    "gibi",
    "daha",
    "cok",
    "veya",
    "ile",
    "gore",
    "sonra",
    "once",
    "kadar",
    "hangi",
    "hangisi",
    "asagidaki",
    "yukaridaki",
    "soru",
    "sorunun",
    "cevap",
    "bilgi",
    "bilgiler",
    "metin",
    "metnin",
    "cumle",
    "cumlede",
    "ogrenci",
    "ogrenciler",
    "ogretmen",
    "cocuk",
    "cocuklar",
    "okul",
    "sinif",
    "sinifta",
    "dort",
    "bes",
    "alti",
    "hayat",
    "hayati",
    "hayatinda",
    "hayatindaki",
    "onemli",
    "olay",
    "olaylar",
    "olaylari",
    "kuzey",
    "guney",
    "dogu",
    "bati",
    "alan",
    "alanlari",
    "kullanim",
    "etki",
    "ozellik",
    "ozellikleri",
    "gelisim",
    "surec",
    "sureci",
    "bilimsel",
    "dogal",
    "insan",
    "yasam",
    "gunluk",
    "temel",
    "iliski",
    "iliskiler",
    "yapisi",
    "anlam",
    "anlami",
    "ifade",
    "ifadeler",
    "tarihi",
    "kisisel",
    "cevre",
    "cevresi",
    "buyuk",
    "ulasim",
    "gunler",
    "cikarma",
    "toplama",
    "carpma",
    "bolme",
    "dunya",
    "sekli",
    "ortak",
    "kesin",
    "zaman",
    "sonuc",
    "metne",
    "dusunce",
    "sirasi",
    "ihtiyac",
    "uretim",
    "dagitim",
    "kimlik",
    "geleneksel",
    "toplumsal",
    "bireysel",
    "zararli",
    "kanit",
    "bilgi",
    "bilginin",
    "teknolojik",
    "yasayan",
    "metre",
    "islem",
    "sekil",
    "tahta",
    "pusula",
    "sosyal",
}

# Ders: (ifade, puan). Uzun ve ayırt edici ifadeler daha ağır.
_SUBJECT_HINTS: dict[str, tuple[tuple[str, int], ...]] = {
    "ilk-turkce": (
        ("es anlam", 10),
        ("zit anlam", 10),
        ("es sesli", 10),
        ("mecaz", 8),
        ("deyim", 8),
        ("atasozu", 8),
        ("noktalama", 10),
        ("yazim", 8),
        ("paragraf", 8),
        ("ana fikir", 8),
        ("ana dusunce", 8),
        ("sozcuk", 6),
        ("sozcugu", 8),
        ("anlaminda", 8),
        ("cumlede", 6),
        ("metne gore", 7),
        ("noktalama", 10),
        ("bilinenler", 6),
        ("kurallar", 5),
        ("alti cizili", 6),
    ),
    "ilk-matematik": (
        ("kesir", 10),
        ("payda", 8),
        ("dogal sayi", 10),
        ("basamak", 8),
        ("yuvarla", 8),
        ("yuvarlayarak", 8),
        ("onluga", 8),
        ("onluk", 7),
        ("carpim", 8),
        ("carpma", 8),
        ("bolme", 8),
        ("toplama", 7),
        ("cikarma", 7),
        ("geometri", 8),
        ("ucgen", 7),
        ("dikdortgen", 7),
        ("mililitre", 8),
        ("kilogram", 7),
        ("oruntu", 8),
        ("simetri", 7),
        ("kactir", 8),
        ("toplam tutar", 8),
        ("fiyat", 6),
        ("mililitre", 8),
        ("ml", 6),
        ("santimetre", 7),
        ("kalan", 5),
    ),
    "ilk-fen": (
        ("besin", 9),
        ("beslenme", 9),
        ("gida", 7),
        ("bilimin", 8),
        ("bilimsel", 7),
        ("dunya nin sekli", 10),
        ("protein", 9),
        ("vitamin", 8),
        ("karbonhidrat", 9),
        ("dengeli beslenme", 10),
        ("miknatis", 10),
        ("elektrik", 8),
        ("ampul", 8),
        ("devre", 7),
        ("fosil", 9),
        ("kayac", 9),
        ("buharlasma", 9),
        ("erime", 7),
        ("karisim", 8),
        ("fotosentez", 9),
        ("geri donusum", 9),
        ("isi", 5),
        ("sicaklik", 7),
        ("selale", 8),
        ("dogal unsur", 9),
        ("kendiliginden", 7),
    ),
    "ilk-sosyal": (
        ("kronolojik", 10),
        ("kimlik", 9),
        ("komsu", 9),
        ("sinir", 7),
        ("harita", 8),
        ("kroki", 9),
        ("yon bul", 8),
        ("yonunde", 6),
        ("kuzeye", 5),
        ("guneye", 5),
        ("doguya", 5),
        ("batiya", 5),
        ("yukselti", 7),
        ("yagis", 6),
        ("gelenek", 8),
        ("milli mucadele", 10),
        ("cocuk hak", 8),
        ("butce", 8),
        ("butce plan", 8),
        ("istek ve ihtiyac", 8),
        ("uretim", 7),
        ("tuketici", 8),
        ("afet", 8),
        ("heyelan", 9),
        ("erozyon", 9),
        ("kultur", 6),
        ("miras", 7),
        ("sadaka", 8),
        ("dayanisma", 7),
        ("buluntu", 7),
        ("mektup", 5),
        ("demokrasi", 8),
        ("rampa", 6),
        ("engelli", 7),
        ("pusula", 7),
        ("pusulasi", 7),
        ("ana yon", 8),
        ("ana yone", 8),
        ("yonunu", 7),
        ("yonlerini", 7),
        ("yosun", 6),
        ("golge", 7),
        ("golgesi", 7),
        ("geleneksel", 7),
        ("kimlik kart", 9),
        ("kisilik", 7),
        ("bireysel fark", 8),
    ),
    "ilk-din": (
        ("peygamber", 10),
        ("namaz", 10),
        ("kuran", 10),
        ("allah", 9),
        ("ibadet", 9),
        ("cami", 6),
        ("dua", 7),
        ("sure", 6),
        ("helal", 8),
        ("abdest", 9),
        ("oruc", 8),
    ),
    "ilk-ingilizce": (
        ("english", 10),
        ("classroom", 8),
        ("which of", 8),
        ("complete the", 8),
    ),
}

_TOPIC_HINTS: dict[str, tuple[tuple[str, int], ...]] = {
    "ilk-tr-sozcuk-anlam": (
        ("es anlam", 12),
        ("zit anlam", 12),
        ("es sesli", 12),
        ("mecaz", 10),
        ("gercek anlam", 10),
        ("deyim", 10),
        ("atasozu", 10),
        ("hece", 8),
        ("sozcugu", 10),
        ("kelimesinin", 10),
        ("es anlamli", 12),
        ("zit anlamli", 12),
    ),
    "ilk-tr-cumle-anlam": (
        ("neden sonuc", 10),
        ("oznel", 10),
        ("nesnel", 10),
        ("karsilastirma", 8),
        ("benzetme", 8),
        ("kisisel gorus", 10),
        ("kanitlanabilir", 8),
        ("abartili", 8),
    ),
    "ilk-tr-paragraf": (
        ("paragraf", 12),
        ("ana fikir", 10),
        ("ana dusunce", 10),
        ("baslik", 7),
        ("hikaye", 7),
        ("ana duygu", 10),
        ("ana duygusu", 10),
        ("iki metnin", 10),
        ("metne hakim", 10),
    ),
    "ilk-tr-gorsel-mantik": (
        ("tablo", 7),
        ("gorsel", 8),
        ("afis", 8),
        ("kod", 5),
        ("grafik", 5),
        ("bilinenler", 8),
        ("kurallar", 6),
        ("fotograf", 7),
        ("sifre", 6),
        ("sifresi", 10),
        ("sifreleme", 12),
        ("kodlardan", 10),
        ("karakter", 6),
        ("bilinmektedir", 8),
    ),
    "ilk-tr-yazim-noktalama": (
        ("noktalama", 12),
        ("yazim", 10),
        ("buyuk harf", 10),
        ("kesme", 6),
    ),
    "ilk-mat-sayilar": (
        ("basamak", 12),
        ("dogal sayi", 12),
        ("yuvarla", 10),
        ("yuvarlayarak", 10),
        ("onluga", 10),
        ("oruntu", 8),
    ),
    "ilk-mat-dort-islem": (
        ("toplama", 10),
        ("cikarma", 10),
        ("carpma", 10),
        ("bolme", 10),
        ("zihinden", 8),
        ("problem", 5),
    ),
    "ilk-mat-kesir": (("kesir", 12), ("payda", 10), ("birim kesir", 12), ("frac", 12)),
    "ilk-mat-geometri": (
        ("ucgen", 10),
        ("kare", 6),
        ("aci", 8),
        ("simetri", 10),
        ("cevre olc", 8),
    ),
    "ilk-mat-olcme": (
        ("litre", 10),
        ("mililitre", 12),
        ("ml", 8),
        ("kilogram", 10),
        ("gram", 7),
        ("saat", 6),
        ("metre", 6),
        ("santimetre", 8),
        ("cm", 6),
    ),
    "ilk-mat-veri": (
        ("sutun grafik", 12),
        ("tablo", 6),
        ("olasilik", 10),
        ("kesin", 4),
    ),
    "ilk-fen-bilim": (("bilim", 8), ("kanit", 7), ("arastirma", 5)),
    "ilk-fen-besinlerimiz": (
        ("besin", 12),
        ("protein", 10),
        ("vitamin", 10),
        ("dengeli", 8),
        ("obezite", 10),
    ),
    "ilk-fen-yer-kabugu": (
        ("fosil", 12),
        ("kayac", 12),
        ("maden", 8),
        ("katman", 8),
        ("dunya nin sekli", 10),
        ("mevsim", 8),
        ("selale", 8),
        ("dogal unsur", 10),
    ),
    "ilk-fen-madde-ozellik": (
        ("madde", 8),
        ("karisim", 10),
        ("kutle", 8),
        ("hacim", 8),
        ("buhar", 8),
        ("erime", 8),
    ),
    "ilk-fen-kuvvet": (("miknatis", 12), ("kuvvet", 8), ("kutup", 8)),
    "ilk-fen-elektrik": (
        ("elektrik", 10),
        ("ampul", 10),
        ("devre", 10),
        ("pil", 6),
        ("enerji kaynak", 8),
    ),
    "ilk-fen-aydinlatma-ses": (
        ("aydinlatma", 10),
        ("isik", 7),
        ("ses kirlil", 10),
        ("gurultu", 8),
    ),
    "ilk-fen-insan-cevre": (
        ("geri donusum", 12),
        ("tasarruf", 8),
        ("atik", 7),
        ("cevre bilinc", 8),
    ),
    "ilk-sos-birlikte": (
        ("kimlik", 12),
        ("kronolojik", 12),
        ("buluntu", 8),
        ("mektup", 6),
        ("empati", 8),
        ("farklilik", 7),
    ),
    "ilk-sos-cografya": (
        ("harita", 10),
        ("kroki", 12),
        ("yon", 6),
        ("komsu", 10),
        ("sinir", 8),
        ("iklim", 8),
        ("heyelan", 10),
        ("erozyon", 10),
        ("afet", 8),
        ("pusula", 6),
        ("pusulasi", 6),
        ("yonunu", 6),
        ("ana yone", 8),
        ("golge", 7),
        ("golgesi", 7),
        ("yonunde", 8),
        ("kuzeye", 6),
        ("yukselti", 8),
        ("yagis", 7),
    ),
    "ilk-sos-milli": (
        ("gelenek", 10),
        ("miras", 10),
        ("sadaka", 10),
        ("dayanisma", 8),
        ("geleneksel", 8),
        ("eski donem", 8),
        ("milli", 7),
        ("oyun", 5),
        ("kultur", 7),
    ),
    "ilk-sos-vatandas": (
        ("hak", 5),
        ("sorumluluk", 7),
        ("demokrasi", 10),
        ("engelli", 8),
        ("rampa", 8),
    ),
    "ilk-sos-ekonomi": (
        ("butce", 12),
        ("istek ve ihtiyac", 10),
        ("uretim", 8),
        ("tuket", 8),
        ("tasarruf", 6),
    ),
    "ilk-sos-teknoloji": (("teknoloji", 10), ("mucit", 10), ("icat", 8)),
    "ilk-din-gunluk": (("helal", 10), ("temizlik", 6), ("subhaneke", 12)),
    "ilk-din-inanc": (("allah", 10), ("iman", 10), ("dua", 7)),
    "ilk-din-peygamber": (("peygamber", 12), ("muhammed", 12), ("mirac", 10)),
    "ilk-din-ahlak": (("ahlak", 10), ("durust", 8), ("sabir", 8), ("adalet", 8)),
    "ilk-din-haklar": (("kuran", 10), ("sure", 7), ("ayet", 8), ("mahrem", 8)),
    "ilk-ing-school": (("school", 8), ("hello", 8), ("country", 6)),
    "ilk-ing-classroom": (("classroom", 10), ("pencil", 6), ("lesson", 6)),
    "ilk-ing-personal": (("hobby", 8), ("clothes", 8), ("weather", 6)),
    "ilk-ing-family": (("mother", 8), ("father", 8), ("family", 8)),
    "ilk-ing-home": (("kitchen", 8), ("bedroom", 8), ("house", 6)),
    "ilk-ing-city": (("hospital", 8), ("animal", 6)),
}


def _fold(text: str) -> str:
    return (text or "").translate(_TR_FOLD).lower()


def _norm(text: str) -> str:
    folded = _fold(text)
    folded = re.sub(r"[^a-z0-9]+", " ", folded)
    return re.sub(r"\s+", " ", folded).strip()


def _words(text: str) -> list[str]:
    return [part for part in _norm(text).split(" ") if part]


_PLURAL = ("ler", "lar", "leri", "lari", "lerin", "larin")
_CASE = (
    "in",
    "un",
    "nin",
    "nun",
    "de",
    "da",
    "te",
    "ta",
    "den",
    "dan",
    "ten",
    "tan",
    "ye",
    "ya",
    "deki",
    "daki",
    "dir",
    "tir",
)
_LONG_CASE = ("i", "si", "yi", "a", "e", "na", "ne")


def _phrase_hit(norm: str, phrase: str) -> bool:
    needle = _norm(phrase)
    if len(needle) < 2:
        return False
    if len(needle) == 2:
        return needle in norm.split()
    padded = f" {norm} "
    if " " in needle:
        return f" {needle} " in padded
    for word in norm.split():
        if word == needle:
            return True
        if not word.startswith(needle):
            continue
        rest = word[len(needle) :]
        if rest in _PLURAL and len(needle) >= 5:
            return True
        if rest in _CASE and len(needle) >= 6:
            return True
        if rest in _LONG_CASE and len(needle) >= 8:
            return True
    return False


def _hint_score(norm: str, hints: tuple[tuple[str, int], ...]) -> int:
    score = 0
    for phrase, weight in hints:
        if _phrase_hit(norm, phrase):
            score += weight
    return score


def _topic_token_score(norm: str, topic: Topic) -> int:
    score = 0
    name = _norm(topic.name)
    if len(name) >= 8 and _phrase_hit(norm, name):
        score += 14
    for token in name.split():
        if len(token) < 5 or token in _STOP:
            continue
        if _phrase_hit(norm, token):
            score += 4
    for sub_name, _hints in subtopic_hint_entries(topic.slug):
        sub = _norm(sub_name)
        if len(sub) >= 12 and " " in sub and f" {sub} " in f" {norm} ":
            score += 10
    score += _hint_score(norm, _TOPIC_HINTS.get(topic.slug, ()))
    return score


def _looks_english(norm: str) -> bool:
    words = norm.split()
    if len(words) < 4:
        return False
    english = {
        "the",
        "and",
        "which",
        "what",
        "where",
        "school",
        "classroom",
        "hello",
        "my",
        "is",
        "are",
    }
    hits = sum(1 for word in words if word in english)
    return hits >= 3


_TR_SKILL = (
    "sozcugu",
    "sozcugunun",
    "sozcuklerin",
    "kelimesinin",
    "es anlam",
    "zit anlam",
    "es anlamli",
    "zit anlamli",
    "es sesli",
    "mecaz",
    "deyim",
    "atasozu",
    "ana dusunce",
    "ana fikir",
    "ana duygu",
    "ana duygusu",
    "metne hakim",
    "iki metnin",
    "noktalama",
    "yazim",
    "kisisel gorus",
    "kanitlanabilir",
    "afisin",
    "tanitim yazisi",
    "cumlede kazan",
    "anlaminda",
    "farkli bir anlamda",
    "gercek anlam",
    "bilinenler",
    "kurallar",
)


def _turkish_skill(norm: str, raw: str) -> bool:
    if any(_phrase_hit(norm, phrase) for phrase in _TR_SKILL):
        return True
    if re.search(r"\(\s*i+\s*\)", _fold(raw or "")):
        return True
    if re.search(r"\(\s*[123]\s*\)", raw or "") and "cumle" in norm:
        return True
    return False


def _strong_math(norm: str, raw: str) -> bool:
    if "frac" in _norm(raw or "") or re.search(r"\d+\s*/\s*\d+", raw or "") or re.search(
        r"\d+\s*[+x×÷]\s*\d+", raw or ""
    ) or re.search(r"\d+\s+-\s+\d+", raw or ""):
        return True
    words = set(norm.split())
    if "kactir" in words or "kac" in words and words.intersection(
        {"cm", "ml", "tl", "litre", "santimetre", "metre"}
    ):
        return True
    if "cm" in words and len(re.findall(r"\d+", raw or "")) >= 2:
        return True
    if "bol" in words and words.intersection({"kalan", "bolum", "bolumu"}):
        return True
    if len(re.findall(r"\d+", raw or "")) >= 3 and words.intersection(
        {"tl", "ml", "litre", "toplam", "tutar", "fiyat", "cm"}
    ):
        return True
    return False


def _heuristic_subject(norm: str, raw: str) -> str:
    if _looks_english(norm):
        return "ilk-ingilizce"
    if _strong_math(norm, raw):
        return "ilk-matematik"
    if _turkish_skill(norm, raw):
        return "ilk-turkce"
    return ""


def classify_ilkokul_question(
    stem: str,
    options: dict[str, str] | None = None,
    raw_text: str = "",
) -> Topic | None:
    """Soru metninden ilkokul ders ve konusunu seçer."""
    topic, _score = classify_ilkokul_question_scored(stem, options, raw_text)
    return topic


def classify_ilkokul_question_scored(
    stem: str,
    options: dict[str, str] | None = None,
    raw_text: str = "",
) -> tuple[Topic | None, int]:
    """4. sınıf konu seçimi ve karşılaştırma puanı."""
    ensure_ilkokul_curriculum()
    parts = [stem or "", raw_text or ""]
    for value in (options or {}).values():
        text = str(value or "").strip()
        folded = (
            text.casefold()
            .replace("ı", "i")
            .translate(str.maketrans("çğıöşü", "cgiosu"))
        )
        if not text or folded == "gorsel sik":
            continue
        parts.append(text)
    blob = "\n".join(parts)
    norm = _norm(blob)
    topics = list(
        Topic.objects.filter(
            is_active=True,
            subject__is_active=True,
            subject__content_bank=Subject.BANK_ILKOKUL,
        ).select_related("subject")
    )
    if not topics:
        return None, 0

    subject_scores: dict[str, int] = {}
    topic_scores: dict[int, int] = {}
    for topic in topics:
        slug = topic.subject.slug
        tscore = _topic_token_score(norm, topic)
        topic_scores[topic.id] = tscore
        subject_scores[slug] = max(subject_scores.get(slug, 0), tscore)
    for slug, hints in _SUBJECT_HINTS.items():
        subject_scores[slug] = subject_scores.get(slug, 0) + _hint_score(norm, hints)

    stem_norm = _norm(stem or "")
    guessed = _heuristic_subject(stem_norm or norm, stem or blob)
    if guessed in {"ilk-ingilizce", "ilk-matematik", "ilk-turkce"}:
        best_slug = guessed
        best_score = 20
    else:
        best_slug = ""
        best_score = 0
        for slug, score in subject_scores.items():
            if score > best_score:
                best_score = score
                best_slug = slug
        if best_score < 6:
            best_slug = "ilk-turkce"

    pool = [topic for topic in topics if topic.subject.slug == best_slug] or topics
    pool.sort(
        key=lambda topic: (topic_scores.get(topic.id, 0), -topic.sort_order),
        reverse=True,
    )
    chosen = pool[0]
    if topic_scores.get(chosen.id, 0) <= 0:
        fallback = _fallback_topic_slug(best_slug, norm, blob)
        for topic in pool:
            if topic.slug == fallback:
                return topic, best_score
        pool.sort(key=lambda topic: (topic.sort_order, topic.id))
        chosen = pool[0]
    return chosen, best_score


def _fallback_topic_slug(subject_slug: str, norm: str, raw: str) -> str:
    if subject_slug == "ilk-turkce":
        if re.search(r"\(\s*i+\s*\)", _fold(raw or "")):
            return "ilk-tr-paragraf"
        if any(
            word in norm
            for word in (
                "tablo",
                "grafik",
                "afis",
                "afisin",
                "gorsel",
                "fotograf",
                "bilinenler",
                "kurallar",
                "sifre",
                "sifresi",
                "sifreleme",
                "kod",
                "bilinmektedir",
            )
        ):
            return "ilk-tr-gorsel-mantik"
        if "noktalama" in norm or "yazim" in norm:
            return "ilk-tr-yazim-noktalama"
        words = set(norm.split())
        if words.intersection({"sozcugu", "kelimesinin", "mecaz", "deyim"}) or any(
            word.startswith("zit") or word.startswith("esanlam") for word in words
        ):
            return "ilk-tr-sozcuk-anlam"
        if any(word.startswith("duygu") or word in {"paragraf", "metin", "hikaye", "dortluk"} for word in words):
            return "ilk-tr-paragraf"
        return "ilk-tr-cumle-anlam"
    if subject_slug == "ilk-matematik":
        if "kesir" in norm or "frac" in norm or re.search(r"\d+\s*/\s*\d+", raw or ""):
            return "ilk-mat-kesir"
        if any(word in norm.split() for word in ("cm", "ml", "litre", "santimetre", "metre", "kilogram")):
            return "ilk-mat-olcme"
        if re.search(r"\d+\s*[+\-x×÷]\s*\d+", raw or "") or "bol" in norm.split():
            return "ilk-mat-dort-islem"
        return "ilk-mat-sayilar"
    if subject_slug == "ilk-sosyal":
        if any(token in norm for token in ("kimlik", "kronolojik", "buluntu", "kisilik")):
            return "ilk-sos-birlikte"
        words = set(norm.split())
        if words.intersection(
            {"yon", "yonu", "yonunde", "yonunu", "yonlerini", "harita", "komsu", "sinir", "iklim", "afet", "pusula", "pusulasi", "yagis", "golge", "golgesi"}
        ) or any(word.startswith("komsu") or word.startswith("pusula") or word.startswith("golge") for word in words):
            return "ilk-sos-cografya"
        if any(token in norm for token in ("butce", "tuketici", "istek")):
            return "ilk-sos-ekonomi"
        if any(token in norm for token in ("engel", "demokrasi", "erisim")):
            return "ilk-sos-vatandas"
        return "ilk-sos-milli"
    if subject_slug == "ilk-fen":
        if any(token in norm for token in ("besin", "beslenme", "protein", "vitamin", "gida")):
            return "ilk-fen-besinlerimiz"
        if any(token in norm for token in ("miknatis", "kutup")):
            return "ilk-fen-kuvvet"
        if any(token in norm for token in ("dogal", "selale", "dunya", "fosil")):
            return "ilk-fen-yer-kabugu"
        return "ilk-fen-bilim"
    if subject_slug == "ilk-din":
        return "ilk-din-gunluk"
    if subject_slug == "ilk-ingilizce":
        return "ilk-ing-school"
    return ""
