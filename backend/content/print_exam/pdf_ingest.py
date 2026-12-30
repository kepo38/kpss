"""İlkokul PDF/görsel → soru kırımı. KPSS OCR prompt’una dokunmaz."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from content.models import PrintExam, Question, Subject, Topic
from content.ocr_gemini import (
    _model_candidates,
    _post_gemini_model_with_retries,
    gemini_configured,
    is_gemini_quota_error,
)

from .bank import (
    ILKOKUL_CURRICULUM,
    bank_for_grade,
    classify_ilkokul_subtopic,
    ensure_grade_curriculum,
)
from .grade3_bank import ILKOKUL3_CURRICULUM
from .difficulty import classify_ilkokul_difficulty
from .constants import MAX_QUESTIONS, OPTION_SET, OPTIONS
from .pdf_duplicates import DuplicateIndex
from .pdf_pages import gemini_blobs
from .pdf_report import IngestResult, limit_warning, salvage_rows, unmatched_warning

_ILKOKUL_PDF_PROMPT = """Bu dosya ilkokul (1–4. sınıf) çoktan seçmeli deneme / föy sayfasıdır.
Görev: görünen her soruyu JSON olarak ayır (kır). Soruyu ÇÖZME.

Kurallar:
- Türkçe karakterleri doğru yaz.
- Matematik varsa LaTeX $...$ kullan.
- Doğru şık yalnızca sayfada açıkça yazılıysa doldur; yoksa dogru boş kalsın.
- Cevap uydurma. Kapak, yönerge, reklam metnini soru sayma.
- DERS TARAMASI ZORUNLU: sayfa üstü / sütun başlığı / şerit (TÜRKÇE, MATEMATİK, FEN BİLİMLERİ, SOSYAL BİLGİLER, DİN KÜLTÜRÜ, İNGİLİZCE) değişene kadar sonraki sorular o derse aittir. Her soruda ders doldur; hepsini Türkçe yazma.

JSON:
{"sorular":[{"ders":"Türkçe","konu":"Okuma","soru_metni":"...","A":"...","B":"...","C":"...","D":"...","E":"...","dogru":""}]}

Ders adları yalnızca: Türkçe, Matematik, Fen Bilimleri, Sosyal Bilgiler, Din Kültürü, İngilizce.
"""
_GRADE3_PDF_PROMPT = _ILKOKUL_PDF_PROMPT.replace(
    "SOSYAL BİLGİLER, DİN KÜLTÜRÜ", "HAYAT BİLGİSİ"
).replace("Sosyal Bilgiler, Din Kültürü", "Hayat Bilgisi").replace(
    "ilkokul (1–4. sınıf)", "ilkokul 3. sınıf"
)

# Fen önce — «yer alan» içindeki «alan» Matematik'e düşmesin; «alan» ipucu kaldırıldı.
_DERS_HINTS = (
    (
        "Fen Bilimleri",
        (
            "fenbilimleri",
            "yerkabugu",
            "kayac",
            "mineral",
            "fosil",
            "maden",
            "besinler",
            "besin",
            "proteinler",
            "protein",
            "vitaminler",
            "vitamin",
            "karbonhidrat",
            "karbonhidratlar",
            "obezite",
            "miknatis",
            "kuvvet",
            "madde",
            "karisim",
            "buharlasma",
            "erime",
            "aydinlatma",
            "isikkirliligi",
            "seskirliligi",
            "geridonusum",
            "elektrik",
            "ampul",
            "dunya",
            "evren",
            "canlilar",
            "enerji",
            "isitisi",
            "fotosentez",
            "solunum",
        ),
    ),
    (
        "Matematik",
        (
            "matematik",
            "kesir",
            "geometri",
            "dogalsayi",
            "carpma",
            "bolme",
            "toplama",
            "cikarma",
            "aci",
            "cevre",
            "alanolc",
            "alanhesab",
            "hacim",
            "olcme",
            "oruntu",
            "ritmik",
            "grafik",
        ),
    ),
    (
        "Sosyal Bilgiler",
        (
            "sosyalbilgiler",
            "millimucadele",
            "milli mucadele",
            "vatandas",
            "cografya",
            "ataturk",
        ),
    ),
    (
        "Din Kültürü",
        ("dinkulturu", "peygamber", "ibadet", "inanc", "namaz", "kuran", "ahlak"),
    ),
    (
        "Hayat Bilgisi",
        ("hayatbilgisi", "hayat bilgisi", "muhtar", "kaymakam", "kroki", "trafik"),
    ),
    ("İngilizce", ("ingilizce", "english", "vocabulary", "complete the")),
    (
        "Türkçe",
        ("turkce", "paragraf", "dilbilgisi", "noktalama", "yazim", "fiil", "sifat"),
    ),
)


def _curriculum_prompt(grade: int = 4) -> str:
    ensure_grade_curriculum(grade)
    lines = []
    subjects = Subject.objects.filter(
        content_bank=bank_for_grade(grade), is_active=True
    ).prefetch_related("topics")
    for subj in subjects:
        topic_names = ", ".join(t.name for t in subj.topics.all() if t.is_active)
        lines.append(f"- {subj.name}: {topic_names}")
    if not lines:
        curriculum = ILKOKUL3_CURRICULUM if int(grade or 4) == 3 else ILKOKUL_CURRICULUM
        for _slug, name, _order, topics in curriculum:
            lines.append(f"- {name}: {', '.join(t[1] for t in topics)}")
    return (
        (_GRADE3_PDF_PROMPT if int(grade or 4) == 3 else _ILKOKUL_PDF_PROMPT)
        + "\nAktif müfredat (ders: konular). konu alanına bunlardan birini yaz:\n"
        + "\n".join(lines)
    )


def _loads_payload(raw: str) -> Any:
    text = (raw or "").strip()
    if not text:
        return {}
    fence = re.search(r"```(?:json)?\s*([\[{].*)\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    brace = text.find("{")
    bracket = text.find("[")
    if brace >= 0 and (bracket < 0 or brace < bracket):
        end = text.rfind("}")
        if end > brace:
            text = text[brace : end + 1]
    elif bracket >= 0:
        end = text.rfind("]")
        if end > bracket:
            text = text[bracket : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


def parse_extracted_questions(raw: str, limit: int | None = MAX_QUESTIONS) -> list[dict]:
    data = _loads_payload(raw)
    rows: list = []
    warnings: list[str] = []
    if not data:
        data = salvage_rows(raw)
        if data:
            warnings.append("Dosyanın tamamı okunamadı; yalnızca okunan bölüm alındı. Kalan sayfaları ayrı yükleyin.")
    incomplete = 0
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for key in ("sorular", "questions", "items"):
            val = data.get(key)
            if isinstance(val, list):
                rows = val
                break
        if not rows and (data.get("soru_metni") or data.get("stem")):
            rows = [data]
    out: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        stem = str(row.get("soru_metni") or row.get("stem") or "").strip()
        if len(stem) < 8:
            incomplete += 1
            continue
        opts = {}
        for letter in OPTIONS:
            opts[letter] = str(
                row.get(letter)
                or row.get(letter.lower())
                or row.get(f"option_{letter.lower()}")
                or ""
            ).strip()[:500]
        if not opts["A"]:
            incomplete += 1
            continue
        dogru = str(row.get("dogru") or row.get("dogru_cevap") or row.get("correct") or "").strip().upper()
        if dogru not in OPTION_SET:
            dogru = ""
        out.append(
            {
                "stem": stem[:8000],
                "ders": str(row.get("ders") or row.get("subject") or "").strip(),
                "konu": str(row.get("konu") or row.get("topic") or "").strip(),
                "options": opts,
                "dogru": dogru,
            }
        )
        if limit and len(out) >= limit:
            break
    if incomplete:
        warnings.append(f"{incomplete} soru, metni veya A şıkkı okunamadığı için atlandı.")
    return IngestResult(out, warnings)


def _fold(s: str) -> str:
    table = str.maketrans("çğıöşüâîû", "cgiosuaiu")
    return (s or "").strip().replace("İ", "i").lower().translate(table).replace(" ", "")


_TR_BOUND = r"a-zçğıöşüâîûA-ZÇĞİÖŞÜÂÎÛ0-9"


def _hint_matches(text: str, key: str) -> bool:
    k = (key or "").strip()
    if len(k) < 4:
        return False
    src = text or ""
    if len(k) >= 7:
        return k.lower() in src.lower()
    escaped = re.escape(k)
    bound_after = rf"(?![{_TR_BOUND}])"
    bound_before = rf"(?<![{_TR_BOUND}])"
    if re.compile(
        bound_before + escaped + bound_after,
        re.IGNORECASE,
    ).search(src):
        return True
    # Türkçe ekli biçimler (ör. kesir → kesirlerinin)
    return bool(
        re.compile(
            bound_before + escaped + rf"(?=[{_TR_BOUND}])",
            re.IGNORECASE,
        ).search(src)
    )


def infer_ders(text: str) -> str:
    """Soru metni / başlıktan ders adı. Kelime sınırı + en güçlü ipucu."""
    src = (text or "").strip()
    if not src:
        return ""
    best_ders = ""
    best_score = 0
    for ders, keys in _DERS_HINTS:
        for key in keys:
            if not _hint_matches(src, key):
                continue
            score = len(key)
            if score > best_score:
                best_score = score
                best_ders = ders
    return best_ders


def resolve_scan_fields(
    row: dict,
    last_ders: str = "",
    last_konu: str = "",
) -> tuple[str, str]:
    """Gemini boş bıraktıysa bir önceki ders başlığını ve metin taramasını kullan."""
    ders = str(row.get("ders") or "").strip() or last_ders
    same = _fold(ders) == _fold(last_ders)
    konu = str(row.get("konu") or "").strip() or (last_konu if same else "")
    if not ders:
        ders = infer_ders(" ".join((konu, str(row.get("stem") or ""))))
    return ders, konu


def _topic_name_hit(konu: str, topic_name: str) -> bool:
    kfold = _fold(konu)
    tf = _fold(topic_name)
    if not kfold or not tf:
        return False
    if kfold == tf:
        return True
    return len(kfold) >= 4 and (kfold in tf or tf in kfold)


def _match_subject(ders: str, subjects: list[Subject]) -> Subject | None:
    dfold = _fold(ders)
    if not dfold:
        return None
    for subj in subjects:
        aliases = {_fold(subj.name), _fold(re.sub(r"^ilk3?-", "", subj.slug or ""))}
        aliases.update(a.replace("-", "") for a in list(aliases))
        if any(
            dfold == a or (len(dfold) >= 4 and (dfold in a or a in dfold))
            for a in aliases
            if len(a) >= 3
        ):
            return subj
    inferred = infer_ders(ders)
    if inferred:
        inf = _fold(inferred)
        for subj in subjects:
            if inf == _fold(subj.name) or inf in _fold(subj.name):
                return subj
    return None


def match_ilkokul_topic(
    ders: str,
    konu: str,
    default: Topic | None,
    stem: str = "",
    grade: int = 4,
    options: dict | None = None,
) -> Topic | None:
    ensure_grade_curriculum(grade)
    subjects = list(
        Subject.objects.filter(
            content_bank=bank_for_grade(grade), is_active=True
        ).prefetch_related("topics")
    )
    all_topics = [t for s in subjects for t in s.topics.all() if t.is_active]
    picked = _match_subject(ders, subjects)
    if konu:
        # Ders belliyse konu önce o derste aranır; başka derse yalnızca tam eşleşme taşır.
        own = [t for t in all_topics if picked is None or t.subject_id == picked.pk]
        for t in own:
            if _fold(konu) == _fold(t.name):
                return t
        for t in own:
            if _topic_name_hit(konu, t.name):
                return t
        for t in all_topics:
            if _fold(konu) == _fold(t.name):
                return t
    guessed_topic = None
    if stem:
        from .ilkokul3_classify import classify_ilkokul3_question_scored
        from .ilkokul_classify import classify_ilkokul_question_scored

        classify = classify_ilkokul3_question_scored if int(grade or 4) == 3 else classify_ilkokul_question_scored
        guessed_topic, score = classify(stem, options)
        if picked is None and default is None and guessed_topic is not None and not ders:
            if score >= 6 or (int(grade or 4) == 3 and guessed_topic.subject.slug != "ilk3-turkce"):
                return guessed_topic
    if picked is None:
        guessed = infer_ders(" ".join((ders, konu, stem)))
        picked = _match_subject(guessed, subjects)
    if picked is None:
        return default
    topics = [t for t in picked.topics.all() if t.is_active]
    if default is not None and default.subject_id == picked.pk and not konu:
        return default
    if guessed_topic is not None and guessed_topic.subject_id == picked.pk:
        return guessed_topic
    if stem:
        hit = infer_ders(stem)
        if hit and _fold(hit) == _fold(picked.name):
            for t in topics:
                if _topic_name_hit(stem, t.name):
                    return t
    return topics[0] if topics else default


def save_extracted_questions(
    rows: list[dict],
    *,
    default_topic: Topic | None,
    exam: PrintExam | None = None,
    grade: int = 4,
) -> list[Question]:
    created = IngestResult(warnings=limit_warning(len(rows)))
    unmatched: list[dict] = []
    last_ders = ""
    last_konu = ""
    seen = DuplicateIndex(grade)
    for row in rows[:MAX_QUESTIONS]:
        ders, konu = resolve_scan_fields(row, last_ders, last_konu)
        last_ders, last_konu = ders or last_ders, konu
        opts = row.get("options") or {}
        if seen.check(str(row.get("stem") or ""), opts):
            continue
        topic = match_ilkokul_topic(
            ders, konu, default_topic, stem=str(row.get("stem") or ""), grade=grade, options=opts
        )
        if topic is None:
            unmatched.append({**row, "ders": ders})
            continue
        sub_blob = " ".join(
            [konu, str(row.get("stem") or ""), *(str(v) for v in opts.values() if v)]
        )
        q = Question(
            public_id=f"ilk_{uuid.uuid4().hex[:10]}",
            topic=topic,
            subtopic=(classify_ilkokul_subtopic(topic.slug, sub_blob) or topic.name)[:160],
            stem=row["stem"],
            option_a=opts.get("A") or "",
            option_b=opts.get("B") or "",
            option_c=opts.get("C") or "",
            option_d=opts.get("D") or "",
            option_e="",
            correct_option=row.get("dogru") or "",
            is_published=True,
            difficulty=classify_ilkokul_difficulty(
                str(row.get("stem") or ""),
                {
                    "A": opts.get("A") or "",
                    "B": opts.get("B") or "",
                    "C": opts.get("C") or "",
                    "D": opts.get("D") or "",
                },
            ),
        )
        q.save()
        seen.remember(q.stem, opts)
        created.append(q)
    created.warnings += unmatched_warning(unmatched)
    reused = 0
    if exam is not None and (created or seen.found):
        existing = list(
            exam.items.order_by("number").values_list("question__public_id", flat=True)
        )
        from .assemble import replace_questions_preserving_key, subject_is_included
        from .week_lock import filter_questions

        added = filter_questions(exam, created)
        # Havuzda zaten olan soru, kopyası açılmadan kitapçığa alınır.
        old = [
            q for q in filter_questions(exam, seen.existing(grade))
            if q.is_published and q.public_id not in existing
            and subject_is_included(exam, q.topic.subject.slug)
        ]
        room = max(0, MAX_QUESTIONS - len(existing))
        if len(added) + len(old) > room:
            created.warnings.append(
                f"Kitapçık en fazla {MAX_QUESTIONS} soru alır; "
                f"{len(added) + len(old) - room} soru kitapçığa eklenmedi."
            )
        take = (added + old)[:room]
        reused = max(0, len(take) - len(added))
        if created or take:
            replace_questions_preserving_key(exam, existing + [q.public_id for q in take])
    created.warnings += seen.warnings(reused)
    return created


def gemini_split_blob(data: bytes, mime: str, grade: int = 4) -> list[dict]:
    if not gemini_configured():
        raise RuntimeError("GEMINI_API_KEY tanımlı değil — PDF kırma çalışmaz.")
    prompt = _curriculum_prompt(grade)
    last: Exception | None = None
    for model in _model_candidates():
        try:
            raw = _post_gemini_model_with_retries(
                data,
                mime,
                model,
                prompt,
                timeout=240 if mime == "application/pdf" else 90,
                json_mode=True,
            )
            rows = parse_extracted_questions(raw, limit=None)
            if rows:
                return rows
            last = RuntimeError(" ".join(rows.warnings) or "PDF’den soru ayrıştırılamadı.")
        except RuntimeError as exc:
            last = exc
            if is_gemini_quota_error(exc):
                raise
            continue
    raise last or RuntimeError("PDF kırma başarısız.")


def ingest_upload(
    data: bytes,
    filename: str,
    *,
    default_topic: Topic | None,
    exam: PrintExam | None = None,
    grade: int = 4,
) -> list[Question]:
    blobs = gemini_blobs(data, filename)
    collected: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []
    for mime, blob in blobs:
        try:
            rows = gemini_split_blob(blob, mime, grade=grade)
        except Exception as exc:
            errors.append(str(exc)[:240])
            continue
        collected.extend(rows)
        warnings += getattr(rows, "warnings", [])
    if not collected:
        raise RuntimeError(errors[0] if errors else "Dosyada soru bulunamadı.")
    created = save_extracted_questions(
        collected,
        default_topic=default_topic,
        exam=exam,
        grade=grade,
    )
    created.warnings = warnings + [f"Bir bölüm okunamadı: {e}" for e in errors] + created.warnings
    return created
