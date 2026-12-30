"""Telegram: ayrı gönderilen görsel + ilkokul sorusunu birlikte okur."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from typing import Any

from content import ocr_gemini as gem
from content.ocr import (
    OPTION_KEYS,
    OcrQuestionResult,
    _peel_embedded_options,
    normalize_turkish_text,
    sanitize_ocr_emphasis,
)
from content.ocr_diagnostics import attach_gemini_success, new_diagnostics

_PAIR_PROMPT = """Sana iki ayrı görsel verildi.
1. görsel: büyük olasılıkla bir soruya ait şekil, tablo, grafik, harita, kroki, afiş veya okuma metni.
2. görsel: bu görsele bağlı çoktan seçmeli bir ilkokul (3. veya 4. sınıf) sorusu.

Önce karar ver:
- ilk_gorsel_soru: 1. görselin kendisi A) B) C) D) gibi cevap şıkları olan bağımsız bir çoktan seçmeli soruysa true, değilse false.
- ilgili: 2. görseldeki soru 1. görsele dayanıyorsa veya 1. görsel bu soruyu destekliyorsa true. İki görsel tamamen farklı konulardaysa false.

Kurallar:
- soru_metni ve siklar YALNIZCA 2. görselden, birebir yazılır. 1. görsel soruya resim olarak eklenecek; içeriğini soru_metnine kopyalama.
- Baştaki soru numarasını ("5." gibi) ve "(Süreç Bileşeni: ...)" gibi kazanım notlarını yazma.
- Türkçe karakterleri doğru yaz. Metinde olmayan kalın/italik ekleme. Matematik ifadelerini $...$ içinde LaTeX ile yaz.
- Yalnızca görselde bulunan şıkları (A–D) yaz. E şıkkı her zaman "".
- Şıklar 2 veya 3 sütunlu tabloysa hücreleri " | " ile ayır ve başlıkları tablo_basliklari dizisine yaz.
- Şıklar metin değil resimse gorisel_siklar true, her şık "Görsel şık" ve sik_kutulari içinde [x, y, w, h] (0–1, YALNIZCA 2. görsele göre). Aksi halde false ve {}.
- dogru_cevap: Soruyu 1. görseldeki bilgileri kullanarak çöz. Yalnızca A, B, C veya D. İşaretli şık varsa onu kullan. Emin değilsen "".
- detayli_cozum: İlkokul öğrencisine uygun, kısa ve Türkçe çözüm. 1. görselden okuduğun değerleri kullan. Olumsuz köklere ("değildir", "söylenemez") dikkat et. Çözümün vardığı şık dogru_cevap ile aynı olmalı. HTML ve # başlık kullanma.

Çıktı yalnızca şu JSON:
{"ilk_gorsel_soru": false, "ilgili": true, "soru_metni": "...", "siklar": {"A": "...", "B": "...", "C": "...", "D": "...", "E": ""}, "tablo_basliklari": [], "dogru_cevap": "A", "detayli_cozum": "...", "gorisel_siklar": false, "sik_kutulari": {}}
"""


@dataclass
class PairedRead:
    ocr: OcrQuestionResult | None = None
    rejected: str = ""
    error: str = ""


def _flag(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in {"true", "evet", "1"}:
            return True
        if low in {"false", "hayır", "hayir", "0"}:
            return False
    return default


def _ask_gemini(figure: tuple[bytes, str], question: tuple[bytes, str]):
    if not gem.gemini_configured():
        raise RuntimeError("GEMINI_API_KEY tanımlı değil.")
    attempts: list[dict[str, Any]] = []
    last_err: Exception | None = None
    for model in gem._model_candidates():
        try:
            raw = gem._post_gemini_model_with_retries(
                figure[0], figure[1], model, _PAIR_PROMPT,
                timeout=60, json_mode=True, extra_images=(question,),
            )
            data = gem._extract_json(raw)
            if not data:
                raise RuntimeError("Gemini JSON ayrıştırılamadı.")
            attempts.append({"model": model, "ok": True, "error": ""})
            return data, model, attempts
        except (RuntimeError, TimeoutError) as exc:
            last_err = exc
            attempts.append({"model": model, "ok": False, "error": str(exc)[:500]})
            if gem.is_gemini_quota_error(exc):
                break
    raise last_err or RuntimeError("Gemini modelleri kullanılamıyor.")


def read_paired_question(
    figure: tuple[bytes, str],
    question: tuple[bytes, str],
    *,
    explicit: bool = False,
) -> PairedRead:
    """Görsel ve soruyu tek istekte okur. Eşleşmiyorsa rejected dolu döner."""
    try:
        data, model, attempts = _ask_gemini(figure, question)
    except Exception as exc:  # noqa: BLE001
        return PairedRead(error=str(exc) or "Gemini hatası")

    if not explicit:
        if _flag(data.get("ilk_gorsel_soru"), False):
            return PairedRead(rejected="önceki fotoğraf kendi başına bir soru")
        if not _flag(data.get("ilgili"), True):
            return PairedRead(rejected="önceki fotoğraf bu soruyla ilgili görünmüyor")

    stem = sanitize_ocr_emphasis(normalize_turkish_text(gem._payload_stem(data)))
    options = _peel_embedded_options(gem._payload_options(data))
    options = {k: (options.get(k) or "") for k in OPTION_KEYS}
    options["E"] = ""
    answer = gem._payload_answer(data)
    solution = gem._payload_solution(data)
    if answer not in ("A", "B", "C", "D"):
        answer, solution = "", ""

    from content.option_image_crop import (
        VISUAL_OPTION_PLACEHOLDER,
        crop_option_images,
        normalize_option_boxes,
    )
    from content.option_table_detect import extract_table_headers

    boxes = normalize_option_boxes(gem._payload_option_boxes(data))
    boxes.pop("E", None)
    crops: dict[str, bytes] = {}
    if gem._payload_options_visual(data):
        crops = crop_option_images(question[0], boxes) or {}
        crops.pop("E", None)
        for key in crops:
            if not options.get(key):
                options[key] = VISUAL_OPTION_PLACEHOLDER
    if not stem or sum(1 for v in options.values() if v) < 3:
        return PairedRead(error="Soru metni veya şıklar okunamadı.")

    diagnostics = new_diagnostics(pipeline="gemini")
    diagnostics["gemini"]["configured"] = True
    attach_gemini_success(diagnostics, model=model, attempts=attempts)
    raw_text = json.dumps(
        {"soru_metni": stem, "siklar": options, "dogru_cevap": answer,
         "detayli_cozum": solution, "esli_gorsel": True},
        ensure_ascii=False,
    )
    return PairedRead(ocr=OcrQuestionResult(
        stem=stem,
        options=options,
        raw_text=raw_text,
        ok=True,
        engine=f"gemini:{model}",
        correct_option=answer,
        solution=solution,
        options_visual=bool(crops),
        option_boxes=boxes or None,
        option_image_bytes=crops or None,
        option_table_headers=extract_table_headers(data.get("tablo_basliklari")) or None,
        diagnostics=diagnostics,
    ))


def paired_ocr_runner(ocr: OcrQuestionResult):
    """ingest_question_from_image için hazır OCR sonucu döndüren çalıştırıcı."""
    from content.question_fingerprint import image_fingerprint, image_phash

    def _run(image, *, mime: str = "image/jpeg"):
        data = image.read()
        return (
            ocr,
            image_fingerprint(io.BytesIO(data)),
            image_phash(io.BytesIO(data)),
            True,
            False,
            "",
        )

    return _run
