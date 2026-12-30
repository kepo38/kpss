"""Telegram «ilkokul» etiketi — soruyu ilkokul havuzuna, çözümle birlikte alır."""

from __future__ import annotations

import re
import uuid

from content.models import Question, Subject, Topic

from .bank import (
    bank_for_grade,
    classify_ilkokul_subtopic,
    ensure_grade_curriculum,
    ensure_ilkokul_curriculum,
)
from .difficulty import classify_ilkokul_difficulty
from .ilkokul3_classify import (
    classify_ilkokul3_question,
    classify_ilkokul3_question_scored,
)
from .ilkokul_classify import (
    _norm,
    _phrase_hit,
    classify_ilkokul_question,
    classify_ilkokul_question_scored,
)

AUTO_ILKOKUL_GRADE = 9
_GRADE3_MARKERS = (
    "hayat bilgisi",
    "muhtar",
    "kaymakam",
    "kroki",
    "ben ve okulum",
    "yuvarlanmis",
    "onluga",
    "yuzluge",
)
_GRADE4_MARKERS = (
    "sosyal bilgiler",
    "din kulturu",
    "peygamber",
    "milli mucadele",
    "namaz",
    "kesirlerle",
)

_TAG = re.compile(r"^#?ilkokul$", re.IGNORECASE)
CALLBACK_DELETE_IMAGE_PREFIX = "ilk_img_del:"


def _is_ilkokul_token(token: str) -> bool:
    raw = (token or "").strip().lstrip("#")
    folded = raw.casefold().replace("ı", "i").replace("İ", "i")
    return folded == "ilkokul" or bool(_TAG.match((token or "").strip()))


def _fold_token(token: str) -> str:
    return (token or "").strip().lstrip("#").casefold().replace("ı", "i").replace("İ", "i")


def split_ilkokul_grade(caption: str) -> tuple[int, str]:
    """0 KPSS, 4 ilkokul, 3 ilkokul 3. Kalan metin çözüm olarak kalır."""
    raw = (caption or "").strip()
    if not raw:
        return 0, ""
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if not lines:
        return 0, ""
    first = lines[0]
    tokens = first.split()
    first_token = tokens[0] if tokens else ""
    folded = _fold_token(first_token)
    grade = 0
    consumed = 0
    if folded in {"ilkokul3", "ilkokul-3"}:
        grade = 3
        consumed = len(first_token)
    elif _is_ilkokul_token(first) or _is_ilkokul_token(first_token):
        grade = AUTO_ILKOKUL_GRADE
        consumed = len(first) if _is_ilkokul_token(first) else len(first_token)
        rest_probe = first[consumed:].strip()
        nxt = rest_probe.split()[0] if rest_probe.split() else ""
        nxt_fold = _fold_token(nxt).rstrip(".")
        forced = 0
        if nxt_fold == "3" or nxt_fold.startswith("3.sinif") or nxt_fold == "3sinif":
            forced = 3
        elif nxt_fold == "4" or nxt_fold.startswith("4.sinif") or nxt_fold == "4sinif":
            forced = 4
        if forced:
            grade = forced
            consumed = len(first) - len(rest_probe) + len(nxt)
            after = rest_probe[len(nxt) :].strip()
            after_fold = _fold_token(after.split()[0]) if after.split() else ""
            if after_fold in {"sinif", "sınıf"}:
                consumed = len(first) - len(after) + len(after.split()[0])
    if not grade:
        return 0, raw
    rest_first = first[consumed:].strip()
    rest_lines = ([rest_first] if rest_first else []) + lines[1:]
    return grade, "\n".join(rest_lines).strip()


def split_ilkokul_caption(caption: str) -> tuple[bool, str]:
    """Alt yazıdaki ilkokul etiketini ayırır. Kalan metin çözüm olarak kalır."""
    grade, rest = split_ilkokul_grade(caption)
    return grade in {3, 4, AUTO_ILKOKUL_GRADE}, rest


def default_ilkokul_topic(grade: int = 4) -> Topic | None:
    ensure_grade_curriculum(grade)
    return (
        Topic.objects.filter(
            is_active=True,
            subject__is_active=True,
            subject__content_bank=bank_for_grade(grade),
        )
        .select_related("subject")
        .order_by("subject__sort_order", "sort_order", "id")
        .first()
    )


def is_ilkokul_question(question: Question | None) -> bool:
    if question is None:
        return False
    topic = getattr(question, "topic", None)
    subject = getattr(topic, "subject", None) if topic is not None else None
    if subject is None and getattr(question, "topic_id", None):
        question = (
            Question.objects.select_related("topic__subject")
            .filter(pk=question.pk)
            .first()
        )
        subject = getattr(getattr(question, "topic", None), "subject", None)
    return bool(subject and subject.content_bank in Subject.ILKOKUL_BANKS)


def _is_visual_option_text(text: str) -> bool:
    folded = (
        (text or "")
        .casefold()
        .replace("ı", "i")
        .translate(str.maketrans("çğıöşü", "cgiosu"))
    )
    return folded.strip() == "gorsel sik"


def _option_image_text(field) -> str:
    if field is None or not getattr(field, "name", ""):
        return ""
    try:
        field.open("rb")
        data = field.read()
    except Exception:
        return ""
    finally:
        try:
            field.close()
        except Exception:
            pass
    if not data:
        return ""
    try:
        from content.ocr import extract_text

        return (extract_text(data) or "").strip()
    except Exception:
        return ""


def classify_options_from_question(question: Question) -> dict[str, str]:
    """Metin şıkkı yoksa görsel şıkkın üzerindeki yazıyı okur."""
    options: dict[str, str] = {}
    for letter in "ABCD":
        key = letter.lower()
        text = (getattr(question, f"option_{key}") or "").strip()
        if text and not _is_visual_option_text(text):
            options[letter] = text
            continue
        options[letter] = _option_image_text(getattr(question, f"option_{key}_image", None))
    return options


def _marker_boost(norm: str, markers: tuple[str, ...]) -> int:
    return 12 if any(_phrase_hit(norm, marker) for marker in markers) else 0


def detect_ilkokul_grade(
    stem: str,
    options: dict[str, str] | None = None,
    raw_text: str = "",
) -> tuple[int, Topic | None]:
    """Soru metnine göre 3. veya 4. sınıf konusunu seçer."""
    topic3, score3 = classify_ilkokul3_question_scored(stem, options, raw_text)
    topic4, score4 = classify_ilkokul_question_scored(stem, options, raw_text)
    blob = "\n".join(
        [stem or "", raw_text or "", *[str(v or "") for v in (options or {}).values()]]
    )
    norm = _norm(blob)
    score3 += _marker_boost(norm, _GRADE3_MARKERS)
    score4 += _marker_boost(norm, _GRADE4_MARKERS)
    if score3 > score4 and topic3 is not None:
        return 3, topic3
    return 4, topic4


def classify_ilkokul_topic(
    stem: str,
    options: dict[str, str] | None = None,
    raw_text: str = "",
    grade: int = 4,
) -> Topic | None:
    """Ders ve konuyu yalnızca ilgili sınıfın ilkokul müfredatından seçer."""
    if int(grade or 4) == 3:
        topic = classify_ilkokul3_question(stem, options, raw_text)
    else:
        topic = classify_ilkokul_question(stem, options, raw_text)
    if topic is not None:
        return topic
    return default_ilkokul_topic(grade)


def place_telegram_question_in_ilkokul(
    question: Question, caption: str = "", grade: int | None = None
) -> Question:
    """OCR kaydını ilkokul havuzuna taşır: ders, konu, seviye, A–D, ilk_ kimlik."""
    options = classify_options_from_question(question)
    question.difficulty = classify_ilkokul_difficulty(
        question.stem or "", options, caption
    )
    if grade is None:
        parsed, _rest = split_ilkokul_grade(caption)
        if parsed in {3, 4}:
            grade = parsed
        else:
            grade, _detected = detect_ilkokul_grade(
                question.stem or "", options, question.stem_below or ""
            )
    topic = classify_ilkokul_topic(
        question.stem or "", options, question.stem_below or "", grade=grade
    )
    if topic is None:
        topic = default_ilkokul_topic(grade)
    if topic is not None:
        question.topic = topic
        if not (question.subtopic or "").strip():
            blob_text = "\n".join([question.stem or "", *options.values()])
            question.subtopic = (
                classify_ilkokul_subtopic(topic.slug, blob_text) or topic.name
            )[:160]
    question.option_e = ""
    if (question.correct_option or "").upper() == "E":
        question.correct_option = ""
    if not (question.public_id or "").startswith("ilk_"):
        question.public_id = f"ilk_{uuid.uuid4().hex[:10]}"
    from content.option_table_detect import detect_option_table

    if question.option_table == Question.OPTION_TABLE_NONE:
        detected_table, updated_stem = detect_option_table(
            question.stem or "", options
        )
        if detected_table != Question.OPTION_TABLE_NONE:
            question.option_table = detected_table
            question.stem = updated_stem
    question.is_published = False
    question.stem_image_position = Question.STEM_IMAGE_ABOVE
    from .print_dpi import ensure_field_file_300dpi

    extra_img_fields: list[str] = []
    for img_field in (
        "image",
        "solution_image",
        "option_a_image",
        "option_b_image",
        "option_c_image",
        "option_d_image",
    ):
        if ensure_field_file_300dpi(getattr(question, img_field, None)):
            extra_img_fields.append(img_field)
    question.save(
        update_fields=[
            "topic",
            "subtopic",
            "stem",
            "option_e",
            "option_table",
            "correct_option",
            "public_id",
            "is_published",
            "difficulty",
            "stem_image_position",
            "updated_at",
            *extra_img_fields,
        ]
    )
    return question


def discard_ilkokul_telegram_question_image(question: Question | None) -> bool:
    """İlkokul soru görselini diskten siler. Görsel yoksa False döner."""
    if question is None or not is_ilkokul_question(question) or not question.image:
        return False
    try:
        question.image.delete(save=False)
    except Exception:  # noqa: BLE001 — dosya yoksa alanı yine temizle
        pass
    question.image = None
    question.save(update_fields=["image", "updated_at"])
    from .layout import set_question_image_box

    set_question_image_box(question, "image", reset=True)
    return True


def ilkokul_image_delete_keyboard(
    question: Question | None,
    base: dict | None = None,
) -> dict | None:
    """İlkokul Telegram görseli varsa silme düğmesini klavyeye ekler."""
    rows: list[list[dict[str, str]]] = []
    if isinstance(base, dict):
        raw_rows = base.get("inline_keyboard") or []
        if isinstance(raw_rows, list):
            rows = [list(row) for row in raw_rows if isinstance(row, list)]
    if (
        question is not None
        and question.image
        and is_ilkokul_question(question)
        and (question.public_id or "").strip()
    ):
        rows.append(
            [
                {
                    "text": "Soru görselini sil",
                    "callback_data": (
                        f"{CALLBACK_DELETE_IMAGE_PREFIX}{question.public_id}"
                    ),
                }
            ]
        )
    if not rows:
        return None
    return {"inline_keyboard": rows}


def handle_ilkokul_image_delete_callback(callback_data: str) -> str | None:
    """Telegram «Soru görselini sil» — ilkokul soru görselini kaldırır."""
    data = (callback_data or "").strip()
    if not data.startswith(CALLBACK_DELETE_IMAGE_PREFIX):
        return None
    public_id = data[len(CALLBACK_DELETE_IMAGE_PREFIX) :].strip()
    if not public_id:
        return "Soru görseli silinemedi."
    question = (
        Question.objects.select_related("topic__subject")
        .filter(public_id=public_id)
        .first()
    )
    if question is None or not is_ilkokul_question(question):
        return "Bu soru ilkokul havuzunda yok."
    if discard_ilkokul_telegram_question_image(question):
        return "Soru görseli silindi. Metin ilkokul havuzunda duruyor."
    return "Bu soruda silinecek soru görseli yok."


def publish_ilkokul_telegram_question(question: Question | None) -> None:
    """Çözüm diyaloğu bitince soruyu ilkokul havuzunda yayınlar."""
    if question is None or not is_ilkokul_question(question):
        return
    if question.is_published:
        return
    question.is_published = True
    question.save(update_fields=["is_published", "updated_at"])


def telegram_panel_destination(question: Question | None) -> str:
    if is_ilkokul_question(question):
        return "Panel → İlkokul → Soru havuzu → çözüm alanında görünür."
    return "Panel → Onay bekleyen sorular → İncele → çözüm alanında görünür."
