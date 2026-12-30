"""Görsel → OCR → Question kaydı (panel ve Telegram ortak)."""

from __future__ import annotations

import io
import re
import uuid
from dataclasses import dataclass
from typing import BinaryIO

from django.core.files.base import ContentFile

from .embeddings import refresh_question_embedding
from .models import OcrIngestLog, Question, Topic
from .ocr import ocr_question_image, sanitize_ocr_emphasis, strip_option_emphasis
from .ocr_diagnostics import compose_error_message, log_ocr_event, merge_diagnostics, new_diagnostics
from .ocr_gemini import (
    gemini_configured,
    gemini_quota_cooldown_active,
    is_gemini_quota_error,
    ocr_question_image_gemini,
)
from .question_fingerprint import (
    content_fingerprint,
    find_duplicate_question,
    image_fingerprint,
    image_phash,
    stem_fingerprint,
)
from .special_question_tags import apply_auto_tags
from .rich_text_storage import normalize_question_for_storage
from .svg_sanitize import sanitize_figure_svg
from .topic_classifier import classify_topic_from_ocr


def _sanitize_figure_svg(raw: str) -> str:
    return sanitize_figure_svg(raw)


def _detect_formula_missing(stem: str, options: dict[str, str], raw_text: str) -> bool:
    text = f"{stem}\n" + "\n".join((options or {}).values())
    raw = raw_text or ""
    raw_has_math = bool(
        re.search(r"[=^√]|\\frac|\\sqrt|\d+\s*/\s*\d+|\d+\s*-\s*\d+\s*/\s*\d+", raw)
    )
    has_latex = "$" in text or r"\frac" in text or r"\sqrt" in text
    return raw_has_math and not has_latex


def _detect_char_drift(stem: str, options: dict[str, str], raw_text: str) -> bool:
    text = f"{stem}\n{raw_text}\n" + "\n".join((options or {}).values())
    if "�" in text:
        return True
    return bool(re.search(r"\?{2,}|[<>]{2,}|[|/\\-]{4,}", text))


def _new_public_id(prefix: str = "q") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _normalize_options(raw: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for letter in "ABCDE":
        val = strip_option_emphasis((raw.get(letter) or "").strip())
        out[letter] = val or "—"
    return out


@dataclass
class IngestQuestionResult:
    ok: bool
    question: Question | None = None
    error: str = ""
    duplicate: Question | None = None
    duplicate_match: str = ""
    partial: bool = False
    engine: str = ""
    topic_auto_detected: bool = False
    # Operator / Telegram: fallback veya kota sonrasi uyari metni
    operator_warning: str = ""


def normalize_correct_option(raw: str) -> str:
    letter = (raw or "").strip().upper()
    return letter if letter in frozenset("ABCDE") else ""


_OPTION_FORM_PLACEHOLDERS = frozenset({"", "—", "-", "Görsel şık"})

# Tesseract / telefon SS artefaktları (| / ll Roma rakamı, UI çöpü)
_CORRUPT_OPTION_UI_RE = re.compile(
    r"(?:Ss\s*o\.|N\s+oru|ipe\s+Bs|NAL\s+FED|�)",
    re.IGNORECASE,
)
# Geçerli "Yalnız I/II/III" korunur (ASCII I ≠ l). Yapışık / küçük-l / | çöpü.
# (?i:Yalnız) yalnızca kelimeyi case-fold eder; ll/I ayrımı case-sensitive kalır.
_CORRUPT_ROMAN_PIPE_RE = re.compile(
    r"(?i:Yalnız)\s*\||\|\s*ve\s*(?i:ll)|(?i:Yalnız)\s*ll\b|^\|\s*ve|"
    r"(?i:Yalnız)[lIi|]{1,5}\b|"  # YalnızlI, Yalnızlil, Yalnızlll (boşluksuz)
    r"(?i:Yalnız)\s+l{1,4}\b|"  # Yalnız l / ll (yalnızca küçük L)
    r"\bİ?velil\b|\bİl\s+velli\b|\bve\s+lll\b|\b1\.1l\s+ve\b|"
    r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])(?:l{2,3}|lI|Il|I[l|]|[l|]I)(?![A-Za-zÇĞİÖŞÜçğıöşü])",
)
# Gemini kaymış etiket: şık değeri yalnızca "B)" / "D." gibi başka bir harf
_OPTION_LABEL_ONLY_RE = re.compile(r"^[A-E][\.\)]\s*$", re.IGNORECASE)
_STEM_UI_JUNK_RE = re.compile(
    r"^\d{1,2}:\d{2}\s|\bNal\s+FED\b",
    re.IGNORECASE,
)


def _option_is_weak(val: str) -> bool:
    return (val or "").strip() in _OPTION_FORM_PLACEHOLDERS


_LATEX_OPTION_RE = re.compile(
    r"(?:^\$[^$]+\$$|^\$\$[\s\S]+\$\$|\\(?:frac|dfrac|tfrac|sqrt|cdot|times|left|right)\b)",
    re.IGNORECASE,
)
_LATEX_SYMBOL_RUN_RE = re.compile(r"^(?:\$[^$\n]+\$\s*)+$")


def _looks_like_valid_latex_option(val: str) -> bool:
    """Geçerli $…$ / \\frac şık metni — OCR çöpü sayılmasın."""
    s = (val or "").strip()
    if not s:
        return False
    if _LATEX_OPTION_RE.search(s):
        return True
    # $\\blacktriangle$ $\\bigstar$ gibi sembol dizisi ters eğik çizgi yüzünden çöp sayılmasın.
    return bool(_LATEX_SYMBOL_RUN_RE.match(s) and "\\" in s)


def _option_is_label_only(val: str) -> bool:
    """Şık metni yalnızca başka bir A–E etiketi (ör. 'B)', 'D.')."""
    return bool(_OPTION_LABEL_ONLY_RE.match((val or "").strip()))


def _option_is_corrupt(val: str) -> bool:
    """Dolu görünen ama OCR/Tesseract çöpü şık metni."""
    s = (val or "").strip()
    if not s or _option_is_weak(s):
        return False
    if _looks_like_valid_latex_option(s):
        return False
    if _option_is_label_only(s):
        return True
    if "�" in s:
        return True
    if _CORRUPT_OPTION_UI_RE.search(s):
        return True
    if _CORRUPT_ROMAN_PIPE_RE.search(s):
        return True
    if len(s) >= 15:
        weird = len(
            re.findall(r"[^\w\sÇĞİÖŞÜçğıöşüâîû.,;:'\"()\-/+*]", s, flags=re.UNICODE)
        )
        if weird >= 3:
            return True
    return False


def _duplicate_long_option_letters(opts: dict[str, str]) -> set[str]:
    """İki şık neredeyse aynı uzun dump — D/E kayması (tam eşit >40, kapsama ≥80)."""
    flagged: set[str] = set()
    items = [
        (letter, (opts.get(letter) or "").strip())
        for letter in "ABCDE"
    ]
    for i, (la, va) in enumerate(items):
        if len(va) <= 40 or _option_is_weak(va) or _looks_like_valid_latex_option(va):
            continue
        for lb, vb in items[i + 1 :]:
            if len(vb) <= 40 or _option_is_weak(vb):
                continue
            if va == vb:
                flagged.add(la)
                flagged.add(lb)
                continue
            shorter, longer = (va, vb) if len(va) <= len(vb) else (vb, va)
            if shorter in longer and len(shorter) >= 80:
                flagged.add(la)
                flagged.add(lb)
    return flagged


def _option_slot_corrupt(opts: dict[str, str], letter: str) -> bool:
    val = opts.get(letter, "")
    return _option_is_corrupt(val) or letter in _duplicate_long_option_letters(opts)


def _count_weak_options(opts: dict[str, str]) -> int:
    return sum(1 for letter in "ABCDE" if _option_is_weak(opts.get(letter, "")))


def _count_corrupt_options(opts: dict[str, str]) -> int:
    dupes = _duplicate_long_option_letters(opts)
    return sum(
        1
        for letter in "ABCDE"
        if _option_is_corrupt(opts.get(letter, "")) or letter in dupes
    )


def _options_need_coalesce(opts: dict[str, str]) -> bool:
    """Bozuk / etiket kayması / çok zayıf şık → stem/raw'dan yeniden ayrıştır."""
    corrupt = _count_corrupt_options(opts)
    if corrupt >= 1:
        return True
    weak = _count_weak_options(opts)
    if weak >= 3:
        return True
    label_only = any(_option_is_label_only(opts.get(letter, "")) for letter in "ABCDE")
    if weak >= 2 and label_only:
        return True
    bare_labels = sum(
        1 for letter in "ABCDE" if _option_is_label_only(opts.get(letter, ""))
    )
    return bare_labels >= 2


def _question_options_dict(question) -> dict[str, str]:
    return {
        letter: (getattr(question, f"option_{letter.lower()}", "") or "").strip()
        for letter in "ABCDE"
    }


def _stem_has_ui_junk(stem: str) -> bool:
    s = (stem or "").strip()
    if not s:
        return False
    if _STEM_UI_JUNK_RE.search(s):
        return True
    if re.match(r"^\d{1,2}:\d{2}.+Soru\s*:", s, re.IGNORECASE | re.DOTALL):
        return True
    return False


def _ocr_log_was_tesseract_fallback(question) -> bool:
    image_hash = (getattr(question, "source_image_hash", "") or "").strip()
    if not image_hash:
        return False
    log = (
        OcrIngestLog.objects.filter(source_image_hash=image_hash)
        .order_by("-created_at")
        .first()
    )
    if not log:
        return False
    engine = (log.engine or "").lower()
    status = (log.status or "").lower()
    if status == OcrIngestLog.STATUS_FALLBACK_SUCCESS:
        return True
    return "tesseract" in engine and "gemini" not in engine


def _question_needs_gemini_repair(question) -> bool:
    """Yayınlanmamış Telegram + Tesseract fallback + bozuk/eksik alan."""
    if not question or not getattr(question, "pk", None):
        return False
    if not question.image or not gemini_configured():
        return False
    if question.is_published:
        return False

    is_telegram_pending = (
        question.submission_source == Question.SUBMISSION_SOURCE_TELEGRAM
    )
    fallback_log = _ocr_log_was_tesseract_fallback(question)
    if not is_telegram_pending and not fallback_log:
        return False

    opts = _question_options_dict(question)
    stem = getattr(question, "stem", "") or ""
    corrupt = _count_corrupt_options(opts)
    weak = _count_weak_options(opts)
    no_solution = not (getattr(question, "solution", "") or "").strip()

    if corrupt >= 1:
        return True
    if weak >= 3:
        return True
    if _stem_has_ui_junk(stem):
        return True
    if fallback_log and no_solution:
        return True
    raw = _ocr_raw_text_for_question(question)
    if _detect_char_drift(stem, opts, raw):
        return True
    return False


def _options_from_raw_blob(raw_text: str) -> dict[str, str]:
    """Ham OCR/Gemini metninden veya JSON'dan şıkları çıkar."""
    from .ocr import OPTION_KEYS, parse_question_text
    from .ocr_gemini import _extract_json, _payload_options

    empty = {k: "" for k in OPTION_KEYS}
    raw = (raw_text or "").strip()
    if not raw:
        return empty
    if "{" in raw:
        data = _extract_json(raw)
        if data:
            opts = _payload_options(data)
            usable = sum(
                1
                for v in opts.values()
                if v
                and not _option_is_weak(v)
                and not _option_is_corrupt(v)
            )
            # ≥2 çıplak etiket (B)/D) → JSON kaymış; metinden ayrıştırmaya düş
            bare = sum(1 for v in opts.values() if _option_is_label_only(v))
            if usable >= 2 and bare < 2:
                return opts
    _, parsed = parse_question_text(raw)
    return parsed


def _ocr_raw_text_for_question(question) -> str:
    """Soru görseliyle eşleşen son OCR log ham metni."""
    from .models import OcrIngestLog

    image_hash = (getattr(question, "source_image_hash", "") or "").strip()
    if image_hash:
        log = (
            OcrIngestLog.objects.filter(source_image_hash=image_hash)
            .order_by("-created_at")
            .first()
        )
        if log:
            return (log.raw_text or log.raw_response or "").strip()
    return ""


def panel_form_options(question) -> dict[str, str]:
    """Panel form/önizleme — boş, placeholder veya bozuk OCR şıklarını tamamla."""
    from .ocr import parse_question_text

    opts = {
        letter: (getattr(question, f"option_{letter.lower()}", "") or "").strip()
        for letter in "ABCDE"
    }
    if not _options_need_coalesce(opts):
        return opts

    stem = getattr(question, "stem", "") or ""
    raw = _ocr_raw_text_for_question(question)
    _, merged = coalesce_ocr_options(stem, opts, raw)
    if _count_weak_options(merged) < _count_weak_options(opts) or (
        _count_corrupt_options(merged) < _count_corrupt_options(opts)
    ):
        opts = merged

    _, parsed = parse_question_text(stem)
    filled = sum(
        1
        for letter in "ABCDE"
        if (parsed.get(letter) or "").strip() and not _option_is_weak(parsed.get(letter, ""))
    )
    if filled >= 3:
        for letter in "ABCDE":
            val = (parsed.get(letter) or "").strip()
            if not val or _option_is_weak(val) or _option_is_corrupt(val):
                continue
            cur = opts.get(letter, "")
            if _option_is_weak(cur) or _option_slot_corrupt(opts, letter):
                opts[letter] = val
    return opts


def maybe_backfill_question_options(question, *, save: bool = True) -> bool:
    """Kayıtta — placeholder şık varsa OCR log/ham metinden doldur."""
    if not question or not getattr(question, "pk", None):
        return False
    before = {
        letter: (getattr(question, f"option_{letter.lower()}", "") or "").strip()
        for letter in "ABCDE"
    }
    if not _options_need_coalesce(before):
        return False
    merged = panel_form_options(question)
    if (
        _count_weak_options(merged) >= _count_weak_options(before)
        and _count_corrupt_options(merged) >= _count_corrupt_options(before)
    ):
        return False
    changed = False
    for letter in "ABCDE":
        val = (merged.get(letter) or "").strip()
        if val and val != before.get(letter, ""):
            setattr(question, f"option_{letter.lower()}", val)
            changed = True
    if changed and save:
        normalize_question_for_storage(question)
        question.save(
            update_fields=[
                "stem",
                "option_a",
                "option_b",
                "option_c",
                "option_d",
                "option_e",
                "solution",
                "updated_at",
            ]
        )
    return changed


def maybe_auto_repair_question_on_panel_get(question, *, save: bool = True) -> bool:
    """Panel GET — bozuk Tesseract/Telegram sorularını kaynak görselden Gemini ile onar."""
    if not _question_needs_gemini_repair(question):
        return False
    result = repair_question_with_gemini(question, dry_run=not save)
    return bool(result.get("ok"))


def question_form_bootstrap(question) -> dict[str, object]:
    """Panel soru formu — önizleme için güvenilir başlangıç verisi."""
    if not question:
        return {}
    opts = panel_form_options(question)
    return {
        "options": opts,
        "solution": (getattr(question, "solution", "") or "").strip(),
        "correct_option": normalize_correct_option(
            getattr(question, "correct_option", "") or ""
        ),
    }


def coalesce_ocr_options(
    stem: str,
    options: dict[str, str] | None,
    raw_text: str = "",
) -> tuple[str, dict[str, str]]:
    """API şıkları boş/placeholder ise stem/ham metin/JSON'dan A–E ayrıştır."""
    from .ocr import OPTION_KEYS, parse_question_text

    opts = {k: (options or {}).get(k, "") or "" for k in OPTION_KEYS}
    if not _options_need_coalesce(opts):
        return (stem or "").strip(), opts

    if raw_text:
        parsed_raw = _options_from_raw_blob(raw_text)
        for key in OPTION_KEYS:
            val = (parsed_raw.get(key) or "").strip()
            if val and not _option_is_corrupt(val) and (
                _option_is_weak(opts.get(key, ""))
                or _option_slot_corrupt(opts, key)
            ):
                opts[key] = val
        if not _options_need_coalesce(opts):
            return (stem or "").strip(), opts

    blob = "\n".join(
        part for part in ((stem or "").strip(), (raw_text or "").strip()) if part
    )
    stem2, parsed = parse_question_text(blob)
    filled = sum(
        1
        for k in OPTION_KEYS
        if (parsed.get(k) or "").strip()
        and not _option_is_weak(parsed.get(k, ""))
        and not _option_is_corrupt(parsed.get(k, ""))
    )
    if filled < 3:
        return (stem or "").strip(), opts
    for key in OPTION_KEYS:
        val = (parsed.get(key) or "").strip()
        if val and not _option_is_corrupt(val) and (
            _option_is_weak(opts.get(key, ""))
            or _option_slot_corrupt(opts, key)
        ):
            opts[key] = val
    out_stem = (stem2 or stem or "").strip()
    return out_stem, opts


def finalize_ocr_options_for_panel(
    stem: str,
    options: dict[str, str] | None,
    raw_text: str = "",
) -> tuple[str, dict[str, str], bool]:
    """Panel OCR JSON: öncül onarımı, coalesce, sonra onarılamayan bozuk şıkları boşalt."""
    from .ocr import format_premise_stem, repair_premise_option

    stem_in = format_premise_stem(stem or "")
    repaired = {
        letter: repair_premise_option((options or {}).get(letter, "") or "")
        for letter in "ABCDE"
    }
    stem_out, opts = coalesce_ocr_options(stem_in, repaired, raw_text)
    opts = {letter: repair_premise_option(opts.get(letter, "") or "") for letter in "ABCDE"}
    corrupt_after = _count_corrupt_options(opts) >= 1
    if corrupt_after:
        for letter in "ABCDE":
            if _option_slot_corrupt(opts, letter):
                opts[letter] = ""
    return stem_out, opts, corrupt_after


def prepare_question_for_panel(question):
    """Panel formunda gösterim — şüpheli OCR italiklerini temizle."""
    if not question:
        return question
    stem = sanitize_ocr_emphasis(getattr(question, "stem", "") or "")
    if stem != (getattr(question, "stem", "") or ""):
        question.stem = stem
    return question


def _normalize_correct_option(raw: str) -> str:
    return normalize_correct_option(raw)


def _compose_fallback_log_error(gemini_error: str, result) -> str:
    """Tesseract fallback satırında ilk Gemini hatasını sakla."""
    primary = (gemini_error or "").strip()
    secondary = (getattr(result, "error", "") or "").strip() if result else ""
    if primary and secondary and secondary not in primary:
        return f"{primary} | tesseract: {secondary}"
    return primary or secondary


def _merge_gemini_into_ocr(ocr, gemini) -> None:
    """Tesseract sonucuna Gemini cevap/çözüm (ve gerekirse metin) ekle."""
    letter = _normalize_correct_option(getattr(gemini, "correct_option", ""))
    if letter:
        ocr.correct_option = letter
    solution = (getattr(gemini, "solution", "") or "").strip()
    if solution:
        ocr.solution = solution
    gemini_stem = (getattr(gemini, "stem", "") or "").strip()
    if gemini_stem:
        ocr.stem = gemini_stem
    gemini_opts = getattr(gemini, "options", None) or {}
    if sum(1 for v in gemini_opts.values() if (v or "").strip()) >= 3:
        ocr.options = gemini_opts
    if getattr(gemini, "figure_svg", ""):
        ocr.figure_svg = gemini.figure_svg


def _apply_gemini_supplement_after_fallback(
    ocr,
    image_bytes: bytes,
    *,
    mime: str = "image/jpeg",
) -> tuple[bool, str, dict[str, object]]:
    """Gemini ilk denemede düştüyse cevap/çözüm için hafif ikinci Gemini çağrısı."""
    meta: dict[str, object] = {
        "attempted": False,
        "ok": False,
        "error": "",
        "model": "",
        "attempts": [],
        "got_answer": False,
        "got_solution": False,
        "got_options": False,
        "got_stem": False,
    }
    if not gemini_configured():
        return False, "", meta
    need_answer = not _normalize_correct_option(getattr(ocr, "correct_option", ""))
    need_solution = not (getattr(ocr, "solution", "") or "").strip()
    need_options = _count_weak_options(getattr(ocr, "options", None) or {}) >= 3 or (
        _count_corrupt_options(getattr(ocr, "options", None) or {}) >= 1
    )
    from content.stem_table_repair import prefer_stem_after_fallback, stem_needs_table_repair

    need_stem_repair = stem_needs_table_repair(getattr(ocr, "stem", "") or "")
    if not need_answer and not need_solution and not need_options and not need_stem_repair:
        return False, "", meta

    from .ocr_gemini import gemini_supplement_answer_solution

    meta["attempted"] = True
    supplement = gemini_supplement_answer_solution(
        image_bytes,
        mime,
        stem=(getattr(ocr, "stem", "") or "").strip(),
        options=getattr(ocr, "options", None) or {},
        need_options=need_options,
        need_stem_repair=need_stem_repair,
    )
    meta["attempts"] = supplement.attempts
    meta["model"] = supplement.model
    if not supplement.ok:
        meta["error"] = supplement.error or "Gemini tamamlama başarısız"
        return False, str(meta["error"]), meta

    letter = _normalize_correct_option(supplement.correct_option)
    solution = (supplement.solution or "").strip()
    if need_answer and letter:
        ocr.correct_option = letter
        meta["got_answer"] = True
    if need_solution and solution:
        ocr.solution = solution
        meta["got_solution"] = True
    if need_options and supplement.options:
        # Corrupt (YalnızlI / B)) slots are NOT weak — must replace them too.
        before = dict(getattr(ocr, "options", None) or {})
        merged_opts = dict(before)
        before_weak = _count_weak_options(before)
        before_corrupt = _count_corrupt_options(before)
        for letter in "ABCDE":
            val = (supplement.options.get(letter) or "").strip()
            if not val or _option_is_corrupt(val):
                continue
            cur = merged_opts.get(letter, "")
            if _option_is_weak(cur) or _option_slot_corrupt(merged_opts, letter):
                merged_opts[letter] = val
        if (
            _count_weak_options(merged_opts) < before_weak
            or _count_corrupt_options(merged_opts) < before_corrupt
        ):
            ocr.options = merged_opts
            meta["got_options"] = True

    extra_stem = (supplement.stem or "").strip()
    if extra_stem or need_stem_repair:
        merged_stem = prefer_stem_after_fallback(
            getattr(ocr, "stem", "") or "", extra_stem
        )
        if merged_stem and merged_stem != (getattr(ocr, "stem", "") or "").strip():
            ocr.stem = merged_stem
            meta["got_stem"] = True

    applied = bool(
        meta["got_answer"]
        or meta["got_solution"]
        or meta["got_options"]
        or meta["got_stem"]
    )
    meta["ok"] = applied
    if not applied:
        meta["error"] = "Gemini tamamlama şık/cevap/çözüm/soru gövdesi döndürmedi"
        return False, str(meta["error"]), meta
    return True, "", meta


def _operator_warning_for_fallback(
    *,
    gemini_failed: bool,
    gemini_error: str,
    correct_option: str,
    options_unreliable: bool = False,
) -> str:
    """Telegram/panel: kota veya bos cevapta sessiz 'Soru alindi' olmasin."""
    if not gemini_failed:
        return ""
    quota = is_gemini_quota_error(gemini_error)
    missing_answer = not (correct_option or "").strip()
    if options_unreliable and quota:
        return (
            "Uyarı: Gemini kota aşıldı; Tesseract yedek şıkları güvenilir değil "
            "(eksik/birleşmiş). Soru yayınlanmadı — kota yenilenince fotoğrafı "
            "yeniden gönderin veya panelden düzeltin."
        )
    if options_unreliable:
        return (
            "Uyarı: Gemini düştü; Tesseract yedek şıkları güvenilir değil "
            "(eksik/birleşmiş). Soru yayınlanmadı — fotoğrafı yeniden gönderin "
            "veya panelden düzeltin."
        )
    if quota and missing_answer:
        return (
            "Uyarı: Gemini kota aşıldı; doğru cevap boş. "
            "Lütfen panelden işaretleyin."
        )
    if quota:
        return (
            "Uyarı: Gemini kota aşıldı; Tesseract yedek kullanıldı. "
            "Panelden kontrol edin."
        )
    if missing_answer:
        return (
            "Uyarı: Gemini düştü; doğru cevap boş. "
            "Lütfen panelden işaretleyin."
        )
    return ""


_OPTION_EMBEDDED_MARK_RE = re.compile(r"(?i)(?<!\w)[A-E]\s*[\)\]]")


def _options_parse_unreliable(opts: dict[str, str]) -> bool:
    filled = sum(
        1
        for letter in "ABCDE"
        if (opts.get(letter) or "").strip()
        and not _option_is_weak(opts.get(letter, ""))
    )
    if filled < 4:
        return True
    for letter in "ABCDE":
        val = opts.get(letter) or ""
        if len(_OPTION_EMBEDDED_MARK_RE.findall(val)) >= 1:
            return True
    return False


def _attach_ocr_diagnostics(
    ocr,
    *,
    pipeline: str,
    gemini_result=None,
    supplement: dict[str, object] | None = None,
) -> dict:
    """Gemini + Tesseract tanılarını tek JSON'da birleştir."""
    diag = new_diagnostics(pipeline=pipeline)
    if gemini_result is not None and getattr(gemini_result, "diagnostics", None):
        diag = merge_diagnostics(diag, gemini_result.diagnostics)
    if getattr(ocr, "diagnostics", None):
        diag = merge_diagnostics(diag, ocr.diagnostics)
    if supplement:
        slot = diag.setdefault("gemini", {})
        if isinstance(slot, dict):
            slot["supplement"] = supplement
    # merge gemini_result.diagnostics pipeline="gemini" ile ezmesin —
    # fallback_success / fallback_failed gorunur kalsin.
    diag["pipeline"] = pipeline
    ocr.diagnostics = diag
    return diag


def _run_ocr(
    image: BinaryIO, *, mime: str = "image/jpeg"
) -> tuple[object, str, str, bool, bool, str]:
    gemini_attempted = False
    gemini_failed = False
    gemini_error = ""
    gemini_result = None
    supplement_diag: dict[str, object] | None = None
    pipeline = "tesseract"
    if hasattr(image, "seek"):
        image.seek(0)
    img_hash = image_fingerprint(image)
    if hasattr(image, "seek"):
        image.seek(0)
    img_phash = image_phash(image)
    if hasattr(image, "seek"):
        image.seek(0)

    if gemini_configured():
        gemini_attempted = True
        img_bytes = image.read()
        gemini_result = ocr_question_image_gemini(img_bytes, mime)
        if gemini_result.ok:
            ocr = gemini_result
            pipeline = "gemini"
        else:
            gemini_failed = True
            gemini_error = gemini_result.error or "Gemini OCR başarısız"
            if hasattr(image, "seek"):
                image.seek(0)
            ocr = ocr_question_image(image)
            pipeline = "fallback_success" if ocr.ok else "fallback_failed"
            if ocr.ok:
                from content.stem_table_repair import prefer_stem_after_fallback

                if gemini_result and (gemini_result.stem or "").strip():
                    merged_stem = prefer_stem_after_fallback(
                        ocr.stem, gemini_result.stem
                    )
                    if merged_stem != (ocr.stem or "").strip():
                        ocr.stem = merged_stem
                # Primary kota/429 veya surec ici cooldown ise supplement
                # ayni kotayi yakar — atla.
                if is_gemini_quota_error(gemini_error) or gemini_quota_cooldown_active():
                    supplement_diag = {
                        "attempted": False,
                        "ok": False,
                        "error": "skipped: Gemini kota/429 — supplement atlandı",
                        "skipped_quota": True,
                        "model": "",
                        "attempts": [],
                        "got_answer": False,
                        "got_solution": False,
                        "got_options": False,
                    }
                else:
                    applied, supplement_err, supplement_diag = (
                        _apply_gemini_supplement_after_fallback(
                            ocr, img_bytes, mime=mime
                        )
                    )
                    if supplement_err and not applied:
                        gemini_error = (
                            f"{gemini_error} | supplement: {supplement_err}"
                            if gemini_error
                            else supplement_err
                        )
    else:
        ocr = ocr_question_image(image)
        pipeline = "tesseract" if ocr.ok else "tesseract_failed"

    diagnostics = _attach_ocr_diagnostics(
        ocr,
        pipeline=pipeline,
        gemini_result=gemini_result if gemini_failed else None,
        supplement=supplement_diag,
    )
    summarized = compose_error_message(
        diagnostics,
        _compose_fallback_log_error(gemini_error, ocr),
    )
    if summarized:
        gemini_error = summarized

    if hasattr(image, "seek"):
        image.seek(0)
    _strip_geometry_solution_on_ocr(ocr)
    return ocr, img_hash, img_phash, gemini_attempted, gemini_failed, gemini_error


# Geometri overlay PNG / otomatik çözüm metni kapalı (yazar panelde çizer).
# True yapılırsa yalnızca annotasyon PNG üretilir; çözüm metni yine yazılmaz.
APPLY_GEOMETRY_ANNOTATION_IMAGE = False


def _strip_geometry_solution_on_ocr(ocr) -> None:
    """Geometri tespitinde ocr.solution'ı boşalt (Tesseract + Gemini yolları)."""
    from .ocr_gemini import strip_geometry_auto_solution

    stem = (getattr(ocr, "stem", "") or "").strip()
    options = getattr(ocr, "options", None) or {}
    figure_svg = getattr(ocr, "figure_svg", "") or ""
    ocr.solution = strip_geometry_auto_solution(
        stem, options, figure_svg, getattr(ocr, "solution", "") or ""
    )


def _maybe_apply_geometry_overlay(
    ocr,
    image_bytes: bytes,
    *,
    mime: str = "image/jpeg",
) -> None:
    """Geometri: çözüm metnini asla overlay'den yazma; PNG annotasyon varsayılan kapalı."""
    _strip_geometry_solution_on_ocr(ocr)
    if not APPLY_GEOMETRY_ANNOTATION_IMAGE:
        return
    existing = getattr(ocr, "annotated_image_bytes", None)
    if isinstance(existing, (bytes, bytearray)) and existing:
        return
    if not gemini_configured():
        return
    from .ocr import _likely_geometry_question
    from .ocr_gemini import _fetch_geometry_solution_overlay
    from .geometry_overlay_renderer import render_geometry_annotations

    stem = (getattr(ocr, "stem", "") or "").strip()
    options = getattr(ocr, "options", None) or {}
    if not _likely_geometry_question(stem, options, stem):
        return
    _overlay_solution, annotations = _fetch_geometry_solution_overlay(
        image_bytes,
        mime,
        stem=stem,
        options=options,
    )
    # overlay_solution bilerek yok sayılır — çözüm metni yazar tarafından yazılır.
    if annotations:
        ocr.geometry_annotations = annotations
        rendered = render_geometry_annotations(image_bytes, annotations)
        if rendered:
            ocr.annotated_image_bytes = rendered


def _log_ingest(
    *,
    topic: Topic | None,
    image_path: str,
    source_image_hash: str,
    source_image_phash: str,
    result,
    duplicate_question: Question | None = None,
    duplicate_match: str = "",
    status: str | None = None,
    gemini_error: str = "",
    error_message: str = "",
) -> None:
    try:
        stem = (getattr(result, "stem", "") or "") if result is not None else ""
        options = (getattr(result, "options", {}) or {}) if result is not None else {}
        raw_text = (getattr(result, "raw_text", "") or "") if result is not None else ""
        ok = bool(getattr(result, "ok", False)) if result is not None else False
        engine = (getattr(result, "engine", "") or "") if result is not None else ""
        used_model = ""
        if engine.startswith("gemini:"):
            used_model = engine.split(":", 1)[1]
            engine = "gemini"
        computed_status = status or (
            OcrIngestLog.STATUS_SUCCESS if ok else OcrIngestLog.STATUS_FAILED
        )
        diagnostics = getattr(result, "diagnostics", None) if result is not None else {}
        if not isinstance(diagnostics, dict):
            diagnostics = {}
        err = compose_error_message(
            diagnostics or None,
            error_message
            or _compose_fallback_log_error(gemini_error, result)
            or (getattr(result, "error", "") or ""),
        )
        OcrIngestLog.objects.create(
            image_path=image_path or "",
            source_image_hash=source_image_hash or "",
            source_image_phash=source_image_phash or "",
            engine=engine,
            used_model=used_model,
            status=computed_status,
            topic=topic,
            duplicate_question=duplicate_question,
            duplicate_match=duplicate_match or "",
            ok=ok,
            error_message=err,
            raw_response=raw_text,
            stem=stem,
            options=options if isinstance(options, dict) else {},
            raw_text=raw_text,
            issue_formula_missing=_detect_formula_missing(stem, options, raw_text),
            issue_char_drift=_detect_char_drift(stem, options, raw_text),
            diagnostics=diagnostics,
        )
        log_ocr_event(
            diagnostics=diagnostics,
            image_path=image_path,
            ok=ok,
            status=computed_status,
        )
    except Exception:
        return


def ingest_question_from_image(
    image: BinaryIO,
    *,
    topic: Topic,
    filename: str = "upload.jpg",
    mime: str = "image/jpeg",
    publish: bool = False,
    submission_source: str = Question.SUBMISSION_SOURCE_TELEGRAM,
    telegram_chat_id: int | None = None,
    telegram_message_id: int | None = None,
    telegram_file_unique_id: str = "",
    allow_duplicate: bool = True,
    auto_classify_topic: bool = False,
    ocr_runner=None,
) -> IngestQuestionResult:
    if hasattr(image, "seek"):
        image.seek(0)
    source_bytes = image.read()
    buffer = io.BytesIO(source_bytes)
    try:
        ocr, img_hash, img_phash, gemini_attempted, gemini_failed, gemini_error = (
            (ocr_runner or _run_ocr)(buffer, mime=mime)
        )
    except Exception as exc:  # noqa: BLE001
        _log_ingest(
            topic=topic,
            image_path=filename,
            source_image_hash="",
            source_image_phash="",
            result=None,
            status=OcrIngestLog.STATUS_FAILED,
        )
        return IngestQuestionResult(ok=False, error=f"OCR hatası: {exc}")

    hard_fail = (not ocr.ok) and not (
        (ocr.stem or "").strip() or (ocr.raw_text or "").strip()
    )
    if hard_fail:
        _log_ingest(
            topic=topic,
            image_path=filename,
            source_image_hash=img_hash,
            source_image_phash=img_phash,
            result=ocr,
            status=OcrIngestLog.STATUS_FAILED,
        )
        return IngestQuestionResult(
            ok=False,
            error=ocr.error or "Görselden metin okunamadı.",
        )

    _maybe_apply_geometry_overlay(ocr, source_bytes, mime=mime)

    stem = sanitize_ocr_emphasis((ocr.stem or "").strip()) or (
        "Aşağıdaki görsele göre cevaplayınız."
    )
    raw_text = getattr(ocr, "raw_text", "") or ""
    stem, opts_parsed = coalesce_ocr_options(
        stem,
        ocr.options or {},
        raw_text,
    )
    opts = _normalize_options(opts_parsed)
    # Normalize sonrası: corrupt≥1 veya (weak≥2 + etiket-only) → yeniden coalesce
    if _options_need_coalesce(opts):
        stem, opts_parsed = coalesce_ocr_options(stem, opts, raw_text)
        opts = _normalize_options(opts_parsed)
    # Telegram/panel kayıt: onarılamayan OCR çöpünü şık alanına yazma.
    stem, opts, _corrupt_opts = finalize_ocr_options_for_panel(stem, opts, raw_text)
    opts = _normalize_options(opts)
    # Styled Tesseract sometimes leaves bogus **bold**; strip when options are unreliable.
    if _options_parse_unreliable(opts) and "**" in (stem or ""):
        stem = re.sub(r"\*\*\*([^*]+)\*\*\*", r"\1", stem)
        stem = re.sub(r"\*\*([^*]+)\*\*", r"\1", stem)
        stem = sanitize_ocr_emphasis(stem)
    from .option_table_detect import detect_option_table

    option_table, stem = detect_option_table(
        stem,
        opts,
        getattr(ocr, "option_table_headers", None),
    )
    figure_svg = _sanitize_figure_svg(getattr(ocr, "figure_svg", "") or "")
    correct_option = _normalize_correct_option(getattr(ocr, "correct_option", ""))
    solution = (getattr(ocr, "solution", "") or "").strip()

    topic_auto_detected = False
    options_look_unreliable = _options_parse_unreliable(opts)
    # Skip keyword auto-topic when options are garbage/partial.
    if auto_classify_topic and not options_look_unreliable:
        classified = classify_topic_from_ocr(
            stem,
            opts,
            getattr(ocr, "raw_text", "") or "",
            topic_slug_hint=getattr(ocr, "topic_slug", "") or "",
            subject_slug_hint=getattr(ocr, "subject_slug", "") or "",
            fallback=topic,
        )
        if classified is not None and classified.source != "fallback":
            topic = classified.topic
            topic_auto_detected = True
    elif auto_classify_topic and options_look_unreliable:
        slug_hint = (getattr(ocr, "topic_slug", "") or "").strip()
        if slug_hint:
            classified = classify_topic_from_ocr(
                stem,
                opts,
                getattr(ocr, "raw_text", "") or "",
                topic_slug_hint=slug_hint,
                subject_slug_hint=getattr(ocr, "subject_slug", "") or "",
                fallback=topic,
            )
            if classified is not None and classified.source == "panel_slug":
                topic = classified.topic
                topic_auto_detected = True

    c_hash = content_fingerprint(
        stem,
        opts["A"],
        opts["B"],
        opts["C"],
        opts["D"],
        opts["E"],
    )
    s_hash = stem_fingerprint(stem)
    dup, match = find_duplicate_question(
        content_hash=c_hash,
        stem_hash=s_hash,
        image_hash=img_hash,
        image_phash_hex=img_phash,
        require_options=any(v != "—" for v in opts.values()),
        stem=stem,
        option_a=opts["A"],
        option_b=opts["B"],
        option_c=opts["C"],
        option_d=opts["D"],
        option_e=opts["E"],
    )
    _log_ingest(
        topic=topic,
        image_path=filename,
        source_image_hash=img_hash,
        source_image_phash=img_phash,
        result=ocr,
        duplicate_question=dup,
        duplicate_match=match,
        status=(
            OcrIngestLog.STATUS_FALLBACK_SUCCESS
            if gemini_attempted and gemini_failed and ocr.ok
            else OcrIngestLog.STATUS_SUCCESS
        ),
        gemini_error=gemini_error,
    )
    if dup and not allow_duplicate:
        return IngestQuestionResult(
            ok=False,
            error=f"Benzer soru zaten var: {dup.public_id}",
            duplicate=dup,
            duplicate_match=match,
        )

    question = Question(
        public_id=_new_public_id(),
        topic=topic,
        stem=stem,
        stem_image_position=(
            Question.STEM_IMAGE_ABOVE
            if submission_source == Question.SUBMISSION_SOURCE_TELEGRAM
            else Question.STEM_IMAGE_BELOW
        ),
        option_a=opts["A"],
        option_b=opts["B"],
        option_c=opts["C"],
        option_d=opts["D"],
        option_e=opts["E"],
        option_table=option_table,
        correct_option=correct_option,
        solution=solution,
        figure_svg=figure_svg,
        source_image_hash=img_hash,
        source_image_phash=img_phash,
        is_published=publish,
        submission_source=submission_source,
        telegram_chat_id=telegram_chat_id,
        telegram_message_id=telegram_message_id,
        telegram_file_unique_id=(telegram_file_unique_id or "").strip(),
    )
    apply_auto_tags(question, only_raise=False)
    options_visual = bool(getattr(ocr, "options_visual", False))
    option_crops = getattr(ocr, "option_image_bytes", None) or {}
    if options_visual and option_crops:
        from .option_image_crop import VISUAL_OPTION_PLACEHOLDER

        question.options_are_images = True
        for letter in "ABCDE":
            current = (getattr(question, f"option_{letter.lower()}") or "").strip()
            if current in ("", "—", "-"):
                setattr(question, f"option_{letter.lower()}", VISUAL_OPTION_PLACEHOLDER)
    # OCR/Telegram tarama görseli uygulamada soru fotoğrafı OLMAZ.
    # Öğrenciye görünen görsel yalnızca panel «Soru fotoğrafı» (stem_image),
    # harita render (map_*) veya «Mevcut görseli koru» ile bilinçli bırakılan dosyadır.
    # (Eski davranış: source_bytes → question.image — istemeden uygulamada görünüyordu.)
    # Geometri annotasyon PNG → solution_image yalnızca bayrak açıkken.
    if APPLY_GEOMETRY_ANNOTATION_IMAGE:
        annotated_bytes = getattr(ocr, "annotated_image_bytes", None)
        if isinstance(annotated_bytes, (bytes, bytearray)) and annotated_bytes:
            question.solution_image.save(
                f"solution_overlay_{question.public_id}.png",
                ContentFile(annotated_bytes),
                save=False,
            )
    normalize_question_for_storage(question)
    question.save()
    if options_visual and option_crops:
        for letter, data in option_crops.items():
            if letter not in "ABCDE" or not data:
                continue
            field_name = f"option_{letter.lower()}_image"
            getattr(question, field_name).save(
                f"opt_{letter}_{question.public_id}.png",
                ContentFile(data),
                save=False,
            )
        question.save(update_fields=[
            "option_a_image",
            "option_b_image",
            "option_c_image",
            "option_d_image",
            "option_e_image",
            "options_are_images",
            "option_a",
            "option_b",
            "option_c",
            "option_d",
            "option_e",
            "updated_at",
        ])
    refresh_question_embedding(question)

    partial = not ocr.ok or not any(
        (ocr.options or {}).get(letter, "").strip() for letter in "ABCDE"
    )
    options_unreliable = bool(gemini_failed) and _options_parse_unreliable(opts)
    if options_unreliable:
        partial = True
    operator_warning = _operator_warning_for_fallback(
        gemini_failed=bool(gemini_failed),
        gemini_error=gemini_error or "",
        correct_option=correct_option,
        options_unreliable=options_unreliable,
    )
    # Bos cevap + fallback: partial uyarisi da gorunsun
    if operator_warning and not correct_option:
        partial = True
    return IngestQuestionResult(
        ok=True,
        question=question,
        duplicate=dup,
        duplicate_match=match,
        partial=partial,
        engine=getattr(ocr, "engine", "") or "",
        topic_auto_detected=topic_auto_detected,
        operator_warning=operator_warning,
    )


def repair_question_with_gemini(
    question: Question,
    *,
    dry_run: bool = False,
    image_bytes: bytes | None = None,
    mime: str = "",
) -> dict:
    """Kaynak görselden Gemini ile cevap/çözüm/metin yenile (Tesseract fallback onarımı)."""
    if image_bytes is None:
        if not question.image:
            return {"ok": False, "error": "Kaynak görsel yok", "pk": question.pk}
        try:
            with question.image.open("rb") as handle:
                image_bytes = handle.read()
        except OSError as exc:
            return {"ok": False, "error": f"Görsel okunamadı: {exc}", "pk": question.pk}
        name = (question.image.name or "").lower()
        if name.endswith(".png"):
            mime = "image/png"
        elif name.endswith(".webp"):
            mime = "image/webp"
        elif name.endswith(".gif"):
            mime = "image/gif"
        else:
            mime = "image/jpeg"
    elif not mime:
        mime = "image/jpeg"
    if not gemini_configured():
        return {"ok": False, "error": "GEMINI_API_KEY tanımlı değil", "pk": question.pk}

    ocr = ocr_question_image_gemini(image_bytes, mime)
    if not ocr.ok:
        return {
            "ok": False,
            "error": ocr.error or "Gemini OCR başarısız",
            "pk": question.pk,
            "public_id": question.public_id,
        }

    updates: dict[str, str] = {}
    stem_raw = (ocr.stem or "").strip()
    stem_out, opts = coalesce_ocr_options(
        stem_raw,
        ocr.options or {},
        getattr(ocr, "raw_text", "") or "",
    )
    if stem_out:
        updates["stem"] = sanitize_ocr_emphasis(stem_out)
    for letter in "ABCDE":
        val = (opts.get(letter) or "").strip()
        if val and not _option_is_weak(val) and not _option_is_corrupt(val):
            updates[f"option_{letter.lower()}"] = val
    letter = _normalize_correct_option(getattr(ocr, "correct_option", ""))
    if letter:
        updates["correct_option"] = letter
    solution = (getattr(ocr, "solution", "") or "").strip()
    # Panelde elle yazılmış çözümü GET otomatik onarımında ezme.
    existing_solution = (getattr(question, "solution", "") or "").strip()
    if solution and not existing_solution:
        updates["solution"] = solution
    figure_svg = _sanitize_figure_svg(getattr(ocr, "figure_svg", "") or "")
    if figure_svg:
        updates["figure_svg"] = figure_svg

    if not dry_run and updates:
        for field, value in updates.items():
            setattr(question, field, value)
        normalize_question_for_storage(question)
        question.save()
        refresh_question_embedding(question)

    return {
        "ok": True,
        "pk": question.pk,
        "public_id": question.public_id,
        "engine": getattr(ocr, "engine", "") or "",
        "updates": updates,
        "dry_run": dry_run,
    }
