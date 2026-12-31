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
from .constants import MAX_POOL_QUESTIONS, MAX_QUESTIONS, OPTION_SET, OPTIONS
from .pdf_chunks import pdf_read_chunks
from .pdf_duplicates import DuplicateIndex
from .pdf_figures import attach_row_figures, needs_figure, options_need_images
from .pdf_key import apply_pdf_answer_key, read_pdf_answer_key
from .pdf_math_marks import normalize_math_marks, normalize_row_marks, prepare_json_text, repair_mark_text
from .pdf_pages import gemini_blobs
from .pdf_report import IngestResult, limit_warning, salvage_rows, unmatched_warning
from .pdf_solve import attach_solutions

_ILKOKUL_PDF_PROMPT = """Bu dosya ilkokul (1–4. sınıf) çoktan seçmeli deneme / föy sayfasıdır.
Görev: görünen her soruyu JSON olarak ayır (kır). Bu adımda çözme; çözüm ayrı yazılır.

Kurallar:
- Türkçe karakterleri doğru yaz.
- Matematik varsa LaTeX $...$ kullan. Çarpma × → $\\times$, bölme ÷ → $\\div$.
- Dikey toplama / çıkarma düz satıra yığma. LaTeX array kullan:
  $$\\begin{array}{r} 632\\color{red}{\\blacktriangle} \\\\ +\\color{orange}{\\blacksquare}381 \\\\ \\hline 9\\color{green}{\\bigstar}10 \\end{array}$$
  Soru cümlesi array'in altında kalsın. \\hphantom kullanma.
- Renkli küçük şekli olduğu gibi koru; şekli silme, yerine sayı yazma.
- Şıkta veya cümlede yalnızca bazı harfler kırmızıysa o harfleri {red}K{/red} yaz. Kelimenin tamamını boyama. Düz metinde renk kaybolursa şıklar birbirinin aynı görünür.
- Harita, kroki, şekil, abaküs, devre, tablo görseli varsa soru_metnine “yukarıdaki” diye bırakma; görseli kutula.
  sayfa bu parçadaki sayfa sırasıdır, 1’den başlar.
  gorsel_kutu: [x, y, w, h] sayfaya göre 0–1. Şekil yoksa boş liste.
  Şıklar şekilse sik_kutulari: {"A": [x, y, w, h], "B": [...], "C": [...], "D": [...]}. Değilse {}.
- soru_no: sorunun kendi dersindeki numarası. Kapak ve cevap anahtarını soru sayma.
- Cevap anahtarında İPTAL yazan soruyu yazma.
  Satır içindeki renk, $...$ dışında yazılsın:
  mavi → {blue}$\\blacktriangledown${/blue}
  kırmızı → {red}$\\blacktriangle${/red}
  turuncu → {orange}$\\blacksquare${/orange}
  yeşil → {green}$\\bigstar${/green}
  $...$ veya array içinde renk etiketi kullanma; \\color{orange}{\\blacksquare} yaz.
  Aynı şekil soru boyunca aynı renk ve aynı işaretle yazılsın.
- Doğru şık yalnızca sayfada açıkça yazılıysa doldur; yoksa dogru boş kalsın.
- Cevap uydurma. Kapak, yönerge, reklam metnini soru sayma.
- DERS TARAMASI ZORUNLU: sayfa üstü / sütun başlığı / şerit (TÜRKÇE, MATEMATİK, FEN BİLİMLERİ, SOSYAL BİLGİLER, DİN KÜLTÜRÜ, İNGİLİZCE) değişene kadar sonraki sorular o derse aittir. Her soruda ders doldur; hepsini Türkçe yazma.

JSON:
{"sorular":[{"ders":"Türkçe","konu":"Okuma","soru_no":1,"sayfa":1,"soru_metni":"...","A":"...","B":"...","C":"...","D":"...","E":"...","dogru":"","gorsel_kutu":[],"sik_kutulari":{}}]}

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
    text = prepare_json_text((raw or "").strip())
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
    raw = prepare_json_text(raw or "")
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
        stem = normalize_math_marks(
            repair_mark_text(str(row.get("soru_metni") or row.get("stem") or ""))
        ).strip()
        if len(stem) < 8:
            incomplete += 1
            continue
        opts = {}
        for letter in OPTIONS:
            opts[letter] = normalize_math_marks(
                repair_mark_text(
                    str(
                        row.get(letter)
                        or row.get(letter.lower())
                        or row.get(f"option_{letter.lower()}")
                        or ""
                    )
                )
            ).strip()[:1500]
        if not opts["A"]:
            incomplete += 1
            continue
        dogru = str(row.get("dogru") or row.get("dogru_cevap") or row.get("correct") or "").strip().upper()
        if dogru in {"IPTAL", "İPTAL"}:
            continue
        if dogru not in OPTION_SET:
            dogru = ""
        soru_no = row.get("soru_no") or row.get("no") or row.get("number")
        sayfa = row.get("sayfa") or row.get("page")
        parsed = normalize_row_marks(
            {
                "stem": stem[:8000],
                "ders": str(row.get("ders") or row.get("subject") or "").strip(),
                "konu": str(row.get("konu") or row.get("topic") or "").strip(),
                "options": opts,
                "dogru": dogru,
            }
        )
        parsed["soru_no"] = int(soru_no) if str(soru_no).isdigit() else 0
        parsed["sayfa"] = int(sayfa) if str(sayfa).isdigit() else 0
        parsed["gorsel_kutu"] = row.get("gorsel_kutu") or row.get("gorsel") or []
        parsed["sik_kutulari"] = row.get("sik_kutulari") or {}
        out.append(parsed)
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


def _row_ready(row: dict) -> bool:
    if str(row.get("dogru") or "") not in OPTION_SET:
        return False
    if not str(row.get("cozum") or "").strip():
        return False
    if needs_figure(row) and not row.get("gorsel_png"):
        return False
    if options_need_images(row) and len(row.get("sik_png") or {}) < 4:
        return False
    return True


def save_extracted_questions(
    rows: list[dict],
    *,
    default_topic: Topic | None,
    exam: PrintExam | None = None,
    grade: int = 4,
) -> list[Question]:
    created = IngestResult(warnings=limit_warning(len(rows), MAX_POOL_QUESTIONS))
    unmatched: list[dict] = []
    last_ders = ""
    last_konu = ""
    seen = DuplicateIndex(grade)
    for row in rows[:MAX_POOL_QUESTIONS]:
        row = normalize_row_marks(row)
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
            solution=str(row.get("cozum") or "")[:8000],
            submission_source=Question.SUBMISSION_SOURCE_PDF,
            is_published=_row_ready(row),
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
        _attach_saved_images(q, row)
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

        added = filter_questions(exam, [q for q in created if q.is_published])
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
    held = sum(1 for q in created if not q.is_published)
    if held:
        created.warnings.append(
            f"{held} soru cevap, çözüm veya şekil eksik olduğu için yayına alınmadı."
        )
    return created


def _attach_saved_images(question: Question, row: dict) -> None:
    from django.core.files.base import ContentFile

    png = row.get("gorsel_png") or b""
    if png:
        question.image.save(f"{question.public_id}.png", ContentFile(png), save=False)
        question.stem_image_position = Question.STEM_IMAGE_ABOVE
        question.save(update_fields=["image", "stem_image_position"])
    crops = row.get("sik_png") or {}
    if not crops:
        return
    fields = []
    for letter, blob in crops.items():
        field = f"option_{letter.lower()}_image"
        if not blob or not hasattr(question, field):
            continue
        getattr(question, field).save(
            f"{question.public_id}_{letter}.png", ContentFile(blob), save=False
        )
        fields.append(field)
    if fields:
        question.options_are_images = True
        question.save(update_fields=[*fields, "options_are_images"])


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
    chunks = pdf_read_chunks(data, filename) or [
        (mime, blob, 0) for mime, blob in gemini_blobs(data, filename)
    ]
    collected: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []
    for mime, blob, page_offset in chunks:
        try:
            rows = gemini_split_blob(blob, mime, grade=grade)
        except Exception as exc:
            errors.append(str(exc)[:240])
            continue
        for row in rows:
            local = int(row.get("sayfa") or 0)
            row["sayfa"] = page_offset + (local - 1 if local else 0)
            row["_blob"] = blob
            row["_mime"] = mime
        collected.extend(rows)
        warnings += getattr(rows, "warnings", [])
    if not collected:
        raise RuntimeError(errors[0] if errors else "Dosyada soru bulunamadı.")
    if (data or b"").lstrip().startswith(b"%PDF") or (filename or "").lower().endswith(".pdf"):
        key, note = read_pdf_answer_key(data)
        if note:
            warnings.append(note)
        collected, key_warnings = apply_pdf_answer_key(collected, key)
        warnings += key_warnings
        warnings += attach_row_figures(data, collected)
    if (data or b"").lstrip().startswith(b"%PDF"):
        warnings += attach_solutions(data, "application/pdf", collected, grade=grade)
    else:
        grouped: dict[int, list[dict]] = {}
        for row in collected:
            grouped.setdefault(id(row.get("_blob")), []).append(row)
        for rows in grouped.values():
            blob = rows[0].get("_blob") or b""
            mime = rows[0].get("_mime") or "application/pdf"
            warnings += attach_solutions(blob, mime, rows, grade=grade)
    for row in collected:
        row.pop("_blob", None)
        row.pop("_mime", None)
    created = save_extracted_questions(
        collected,
        default_topic=default_topic,
        exam=exam,
        grade=grade,
    )
    created.warnings = warnings + [f"Bir bölüm okunamadı: {e}" for e in errors] + created.warnings
    return created
