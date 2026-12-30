"""3. sınıf sorularında ders ve konu ipuçları. Kökler sözcük başıyla eşleşir."""

from __future__ import annotations

import re

from .ilkokul_classify import _norm, _strong_math, _turkish_skill

# Konu → (güçlü kökler, zayıf kökler). Boşlukla biten kök tam sözcüktür.
TOPIC_HINTS: dict[str, tuple[str, str]] = {
    "ilk3-tr-sozcuk": ("es anlam|zit anlam|es sesli|es ses|mecaz|gercek anlam|deyim|atasoz|hece|sozluk sira|alfabe|on ad |on adlar|adil |adillar|eylem bildiren", "sozcug|sozcuk|kelime"),
    "ilk3-tr-cumle": ("neden sonuc|kuralli cumle|anlamli ve kuralli|benzetme|abart|hayal urunu|karsilastirma cumle", "cumle"),
    "ilk3-tr-paragraf": ("ana fikir|ana duygu|ana dusunce|5n1k|paragraf|metne gore|metnin|bu metin|hikaye unsur|dize |dizeler|siir", "hikaye|baslik|metin"),
    "ilk3-tr-gorsel": ("afis|levha|sozel mantik", "gorsel"),
    "ilk3-tr-yazim": ("noktalama|yazim yanlis|yazim kural|yazimi|buyuk harf|kesme isaret|unlem|soru isaret|virgul|satir sonu", ""),
    "ilk3-mat-sayilar": ("basamak|yuvarla|onlug|yuzlug|ritmik|dogal sayi|tek sayi|cift sayi|oruntu", "sayi"),
    "ilk3-mat-kesir-olcu": ("kesir|kesr|payda|ceyrek|santimetre|kilometre|kilogram|cm |kg |km |akrep|yelkovan|kurus", "yarim|dakika|metre|gram|tl |lira|saat"),
    "ilk3-mat-dort-islem": ("toplama islem|cikarma islem|carpma|bolme islem|isleminin|islem sonuc|carpimi|bolumu kac|kalani|zihinden", "toplam|kalan|esit paylas"),
    "ilk3-mat-geometri": ("geometrik|ucgen|dikdortgen|silindir|prizma|ayrit|cevre uzunlu|cevresi|litre|mililitre|ml ", "kure|kup|kenar"),
    "ilk3-mat-simetri": ("simetri", ""),
    "ilk3-mat-veri": ("cetele|siklik tablo|nesne grafi|sekil grafi|nokta grafi", "grafik|grafi"),
    "ilk3-fen-bilim": ("bilim insan|bilimsel|deney |deneyi|deneyde|deneyler|gozlem yap", ""),
    "ilk3-fen-canlilar": ("canlilar|cansiz|mantar|mikroskob|yasam dongu|omurgali|omurgasiz", "bitki|hayvan"),
    "ilk3-fen-yer": ("kayac|maden|mineral|fosil|paleontolog", ""),
    "ilk3-fen-madde": ("madde|karisim|kati hal|sivi hal|gaz hal|suzme|eleme", "kati |sivi |gaz "),
    "ilk3-fen-hareket": ("kuvvet|itme|cekme |sallanma|donme hareket|hizlanma|yavaslama", "hareket"),
    "ilk3-fen-elektrik": ("elektri|priz|akumulator|jenerator", "pil |batarya"),
    "ilk3-fen-toprak": ("tarim|topragin|toprak cesit|humus|erozyon|fide", "toprak|toprag"),
    "ilk3-fen-yasam": ("yasam alan|habitat|nesli tuken|canli cesit", ""),
    "ilk3-hayat-okul": ("cocuk hak|guclu yon|okul kural|okul kaynak|kimlik kart|bireysel fark", "meslek|sorumlulu"),
    "ilk3-hayat-saglik": ("trafik|yaya gecid|emniyet kemer|dengeli beslen|kisisel bakim|kisisel temizl|hijyen|acil durum|112 ", "saglik|guvenli|besin"),
    "ilk3-hayat-aile": ("komsuluk|butce|bilincli tuket|istek ve ihtiyac|yardimlasma|ev isler", "aile|komsu|ihtiyac"),
    "ilk3-hayat-ulke": ("muhtar|kaymakam|vali |valilik|belediye|milli bayram|cumhuriyet bayram|23 nisan|29 ekim|tarihi mekan|geleneksel cocuk oyun|milli kultur", "ataturk|bayram"),
    "ilk3-hayat-cevre": ("kroki|pusula|ana yon|kuzey|guney|dogu yon|bati yon|deprem|dogal afet|geri donusum|kutup yildiz", "cevre"),
    "ilk3-hayat-bilim": ("teknoloj|icat|bulus", "sanat"),
    "ilk3-ing-school": ("hello|my name|nice to meet|good morning|goodbye|teacher|library|canteen|garden", "school|name"),
    "ilk3-ing-classroom": ("classroom|pencil|eraser|ruler|notebook|scissors|colour|color|stand up|sit down|open your|close your", "book|desk|board|red |blue |green |yellow |number|how many"),
    "ilk3-ing-personal": ("hair|eyes|tall|happy|sad |angry|tired|shirt|jacket|dress|shoes|coat|season|summer|winter|spring|autumn", "short|wear"),
    "ilk3-ing-family": ("family|mother|father|sister|brother|grandmother|grandfather|how old|years old|hobby|get up", "can |play"),
    "ilk3-ing-homes": ("farm|cow|sheep|horse|chicken|duck|goat|animal|village", "house|home|cat |dog "),
    "ilk3-ing-city": ("breakfast|lunch|dinner|food|menu|pizza|sandwich|would you like|i d like|soup|cheese", "milk|bread|apple|eat|drink"),
}

_ENGLISH = set(
    "the and which what where who whose when why how is are am was this that these those "
    "my your his her their i you he she it we they have has do does can there one "
    "look choose answer read complete match find circle listen write following correct "
    "word sentence picture question true false not in on under with from of to".split()
)
_TR_CHARS = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
_TR_WORDS = {"ve", "bir", "hangi", "hangisi", "hangisidir", "asagidaki", "asagidakilerden", "bu", "ile", "icin", "nedir", "kac"}


def _hits(norm: str, spec: str) -> int:
    padded = f" {norm} "
    return sum(1 for stem in spec.split("|") if stem and f" {stem}" in padded)


def topic_hint(slug: str, norm: str) -> int:
    strong, weak = TOPIC_HINTS.get(slug, ("", ""))
    return 6 * _hits(norm, strong) + 2 * _hits(norm, weak)


def looks_english(raw: str) -> bool:
    words = _norm(raw).split()
    if not words or _TR_CHARS.search(raw or ""):
        return False
    hits = sum(w in _ENGLISH for w in words)
    if any(w in _TR_WORDS for w in words):
        return False
    return hits >= 2 and hits / len(words) >= 0.2


def obvious_subject(stem: str, blob: str) -> str:
    """Metnin biçiminden kesin anlaşılan ders."""
    text = stem or blob
    norm = _norm(text)
    if looks_english(text) or (not _TR_CHARS.search(blob) and looks_english(blob)):
        return "ilk3-ingilizce"
    if re.search(r"\d\s*[+×÷*]\s*\d|\\(times|div|frac)", text) or "isleminin sonucu" in norm:
        return "ilk3-matematik"
    if _turkish_skill(norm, text):
        return "ilk3-turkce"
    return ""


def math_bonus(stem: str, options: list[str]) -> int:
    norm = _norm(stem)
    bonus = 6 if _strong_math(norm, stem) else 0
    numeric = [o for o in options if re.fullmatch(r"[\s$]*[\d.,:/]+\s*(cm|m|km|kg|g|tl|l|ml|lira|metre|litre)?[\s$]*", o.lower())]
    if len(numeric) >= 3:
        bonus += 6
    if re.search(r"\d", stem or "") and re.search(r"\bkac(tir|ar|i|ini)?\b", norm):
        bonus += 4
    return bonus


def fallback_topic(subject: str, raw: str) -> str:
    norm = _norm(raw)
    if subject == "ilk3-matematik":
        if "frac" in norm or re.search(r"\d\s*/\s*\d", raw):
            return "ilk3-mat-kesir-olcu"
        if re.search(r"\d\s*[+\-×÷*x]\s*\d|\\(times|div)", raw) or len(re.findall(r"\d+", raw)) >= 2 and "kac" in norm:
            return "ilk3-mat-dort-islem"
        return "ilk3-mat-sayilar"
    if subject == "ilk3-turkce":
        return "ilk3-tr-paragraf" if len(norm.split()) > 25 else "ilk3-tr-cumle"
    return ""
