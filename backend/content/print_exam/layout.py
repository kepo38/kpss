"""Kitapçık soru sırası ve küçük dikey kaydırma."""

from __future__ import annotations

from content.models import PrintExam, PrintExamItem

NUDGE_MIN_MM = -8.0
NUDGE_MAX_MM = 12.0
NUDGE_STEP_MM = 1.0
IMG_W_MIN_MM = 10.0
IMG_W_MAX_MM = 100.0
IMG_OFFSET_MIN_MM = -90.0
IMG_OFFSET_MAX_MM = 90.0
VALID_STEM_IMAGE_FIELDS = {"image", "image_2"}
IMAGE_SIDES = {"left", "center", "right"}


def _kind(kind: str) -> str:
    return "B" if (kind or "A").strip().upper() == "B" else "A"


def _store(exam: PrintExam) -> dict:
    stored = exam.print_options if isinstance(exam.print_options, dict) else {}
    raw = stored.get("question_layout")
    return dict(raw) if isinstance(raw, dict) else {}


def _write(exam: PrintExam, layout: dict) -> None:
    stored = dict(exam.print_options) if isinstance(exam.print_options, dict) else {}
    stored["question_layout"] = layout
    exam.print_options = stored
    exam.save(update_fields=["print_options", "updated_at"])


def clamp_nudge(value) -> float:
    try:
        mm = float(value)
    except (TypeError, ValueError):
        mm = 0.0
    mm = max(NUDGE_MIN_MM, min(NUDGE_MAX_MM, mm))
    return round(mm, 1)


def nudge_map(exam: PrintExam, kind: str = "A") -> dict[str, float]:
    layout = _store(exam)
    raw = layout.get("nudge")
    if not isinstance(raw, dict):
        return {}
    bucket = raw.get(_kind(kind))
    if not isinstance(bucket, dict):
        return {}
    out: dict[str, float] = {}
    for pid, value in bucket.items():
        key = str(pid or "").strip()
        if not key:
            continue
        mm = clamp_nudge(value)
        if mm:
            out[key] = mm
    return out


def packed_signature(exam: PrintExam, kind: str = "A") -> str:
    layout = _store(exam)
    raw = layout.get("packed_sig")
    if not isinstance(raw, dict):
        return ""
    return str(raw.get(_kind(kind)) or "").strip()


def apply_custom_b_order(exam: PrintExam, default_ids: list[str]) -> list[str]:
    """Kayıtlı B sırası aynı soruları kapsıyorsa ders grupları içinde kullanılır."""
    layout = _store(exam)
    custom = layout.get("b_order")
    if not isinstance(custom, list) or not default_ids:
        return default_ids
    wanted = [str(pid or "").strip() for pid in custom if str(pid or "").strip()]
    if sorted(wanted) != sorted(default_ids):
        return default_ids
    rank = {pid: i for i, pid in enumerate(wanted)}
    by_id = {
        item.question.public_id: item.question.topic.subject.slug
        for item in PrintExamItem.objects.filter(exam=exam).select_related(
            "question__topic__subject"
        )
    }
    grouped: dict[str, list[str]] = {}
    extra: list[str] = []
    for pid in default_ids:
        slug = by_id.get(pid) or ""
        if slug:
            grouped.setdefault(slug, []).append(pid)
        else:
            extra.append(pid)
    ordered: list[str] = []
    seen: set[str] = set()
    for pid in default_ids:
        slug = by_id.get(pid) or ""
        if not slug or slug in seen:
            continue
        seen.add(slug)
        group = grouped.get(slug) or []
        group.sort(key=lambda item: rank.get(item, 10**6))
        ordered.extend(group)
    extra.sort(key=lambda item: rank.get(item, 10**6))
    ordered.extend(extra)
    return ordered


def _subject_slug(exam: PrintExam, public_id: str) -> str:
    item = (
        PrintExamItem.objects.filter(exam=exam, question__public_id=public_id)
        .select_related("question__topic__subject")
        .first()
    )
    if item is None:
        return ""
    return item.question.topic.subject.slug


def reorder_question(
    exam: PrintExam,
    kind: str,
    public_id: str,
    *,
    target_id: str = "",
    delta: int = 0,
    place: str = "",
) -> list[str]:
    from .assemble import booklet_public_ids, replace_questions_preserving_key

    kind = _kind(kind)
    ids = booklet_public_ids(exam, kind)
    if public_id not in ids:
        raise ValueError("Soru bu kitapçıkta yok.")
    slug = _subject_slug(exam, public_id)
    group = [pid for pid in ids if _subject_slug(exam, pid) == slug]
    if public_id not in group:
        raise ValueError("Soru sırası okunamadı.")
    src = group.index(public_id)
    if target_id:
        if target_id not in group:
            raise ValueError("Sorular yalnızca aynı ders içinde yer değiştirir.")
        if target_id == public_id:
            return ids
        where = str(place or "").strip().lower()
        if where in {"before", "after"}:
            group.pop(src)
            dst = group.index(target_id)
            if where == "after":
                dst += 1
            group.insert(dst, public_id)
        else:
            dst = group.index(target_id)
            group[src], group[dst] = group[dst], group[src]
    elif delta:
        dst = src + (1 if delta > 0 else -1)
        if dst < 0 or dst >= len(group):
            return ids
        group[src], group[dst] = group[dst], group[src]
    else:
        return ids
    rebuilt: list[str] = []
    used = False
    for pid in ids:
        if _subject_slug(exam, pid) == slug:
            if not used:
                rebuilt.extend(group)
                used = True
            continue
        rebuilt.append(pid)
    from .pack import order_signature

    if kind == "A":
        replace_questions_preserving_key(exam, rebuilt)
    else:
        layout = _store(exam)
        layout["b_order"] = rebuilt
        _write(exam, layout)
    layout = _store(exam)
    packed = layout.get("packed_sig")
    if not isinstance(packed, dict):
        packed = {}
    packed[kind] = order_signature(rebuilt)
    layout["packed_sig"] = packed
    _write(exam, layout)
    return rebuilt


def set_nudge(exam: PrintExam, kind: str, public_id: str, dy_mm) -> float:
    kind = _kind(kind)
    if not PrintExamItem.objects.filter(exam=exam, question__public_id=public_id).exists():
        raise ValueError("Soru bu kitapçıkta yok.")
    layout = _store(exam)
    nudge = layout.get("nudge")
    if not isinstance(nudge, dict):
        nudge = {}
    bucket = nudge.get(kind)
    if not isinstance(bucket, dict):
        bucket = {}
    mm = clamp_nudge(dy_mm)
    if mm:
        bucket[public_id] = mm
    else:
        bucket.pop(public_id, None)
    nudge[kind] = bucket
    layout["nudge"] = nudge
    _write(exam, layout)
    return mm


def clamp_image_box(raw) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {"w_mm": 0.0, "x_mm": 0.0, "y_mm": 0.0}
    try:
        w = float(raw.get("w_mm") or 0.0)
    except (TypeError, ValueError):
        w = 0.0
    if w > 0:
        w = round(max(IMG_W_MIN_MM, min(IMG_W_MAX_MM, w)), 2)
    else:
        w = 0.0
    try:
        x = float(raw.get("x_mm") or 0.0)
    except (TypeError, ValueError):
        x = 0.0
    try:
        y = float(raw.get("y_mm") or 0.0)
    except (TypeError, ValueError):
        y = 0.0
    x = round(max(IMG_OFFSET_MIN_MM, min(IMG_OFFSET_MAX_MM, x)), 2)
    y = round(max(IMG_OFFSET_MIN_MM, min(IMG_OFFSET_MAX_MM, y)), 2)
    return {"w_mm": w, "x_mm": x, "y_mm": y}


def image_box_map(exam: PrintExam, kind: str = "A") -> dict[str, dict[str, float]]:
    layout = _store(exam)
    raw = layout.get("image_box")
    if not isinstance(raw, dict):
        return {}
    bucket = raw.get(_kind(kind))
    if not isinstance(bucket, dict):
        return {}
    out: dict[str, dict[str, float]] = {}
    for pid, value in bucket.items():
        key = str(pid or "").strip()
        if not key:
            continue
        box = clamp_image_box(value)
        if box["w_mm"] or box["x_mm"] or box["y_mm"]:
            out[key] = box
    return out


def normalize_image_field(field: str | None) -> str:
    name = (field or "image").strip()
    return "image_2" if name == "image_2" else "image"


def image_box_key(public_id: str, field: str | None = "image") -> str:
    pid = str(public_id or "").strip()
    if normalize_image_field(field) == "image_2":
        return f"{pid}::image_2"
    return pid


def normalize_image_side(raw) -> str:
    side = str(raw or "").strip().lower()
    return side if side in IMAGE_SIDES else "center"


def question_image_side(question) -> str:
    raw = getattr(question, "image_layout", None)
    if not isinstance(raw, dict):
        return "center"
    return normalize_image_side(raw.get("side"))


def set_question_image_side(question, side: str) -> str:
    stored = (
        dict(question.image_layout)
        if isinstance(getattr(question, "image_layout", None), dict)
        else {}
    )
    value = normalize_image_side(side)
    if value == "center":
        stored.pop("side", None)
    else:
        stored["side"] = value
    question.image_layout = stored
    question.save(update_fields=["image_layout"])
    return value


def set_image_side(exam: PrintExam, public_id: str, side: str) -> str:
    item = (
        PrintExamItem.objects.filter(exam=exam, question__public_id=public_id)
        .select_related("question")
        .first()
    )
    if item is None:
        raise ValueError("Soru bu kitapçıkta yok.")
    return set_question_image_side(item.question, side)


def question_image_box(question, field: str = "image") -> dict[str, float] | None:
    raw = getattr(question, "image_layout", None)
    if not isinstance(raw, dict):
        return None
    entry = raw.get(normalize_image_field(field))
    if not isinstance(entry, dict):
        return None
    box = clamp_image_box(entry)
    return box if (box["w_mm"] or box["x_mm"] or box["y_mm"]) else None


def set_question_image_box(
    question,
    field: str = "image",
    *,
    w_mm=None,
    x_mm=None,
    y_mm=None,
    reset: bool = False,
) -> dict[str, float] | None:
    key = normalize_image_field(field)
    stored = (
        dict(question.image_layout)
        if isinstance(getattr(question, "image_layout", None), dict)
        else {}
    )
    if reset:
        stored.pop(key, None)
        result = None
    else:
        prev = clamp_image_box(stored.get(key))
        merged = clamp_image_box(
            {
                "w_mm": prev["w_mm"] if w_mm is None else w_mm,
                "x_mm": prev["x_mm"] if x_mm is None else x_mm,
                "y_mm": prev["y_mm"] if y_mm is None else y_mm,
            }
        )
        if merged["w_mm"] or merged["x_mm"] or merged["y_mm"]:
            stored[key] = merged
            result = merged
        else:
            stored.pop(key, None)
            result = None
    question.image_layout = stored
    question.save(update_fields=["image_layout"])
    return result


def set_image_box(
    exam: PrintExam,
    kind: str,
    public_id: str,
    *,
    field: str = "image",
    w_mm=None,
    x_mm=None,
    y_mm=None,
    reset: bool = False,
) -> dict[str, float] | None:
    kind = _kind(kind)
    if not PrintExamItem.objects.filter(exam=exam, question__public_id=public_id).exists():
        raise ValueError("Soru bu kitapçıkta yok.")
    key = image_box_key(public_id, field)
    layout = _store(exam)
    boxes = layout.get("image_box")
    if not isinstance(boxes, dict):
        boxes = {}
    bucket = boxes.get(kind)
    if not isinstance(bucket, dict):
        bucket = {}
    if reset:
        bucket.pop(key, None)
        result = None
    else:
        prev = clamp_image_box(bucket.get(key))
        merged = clamp_image_box(
            {
                "w_mm": prev["w_mm"] if w_mm is None else w_mm,
                "x_mm": prev["x_mm"] if x_mm is None else x_mm,
                "y_mm": prev["y_mm"] if y_mm is None else y_mm,
            }
        )
        if merged["w_mm"] or merged["x_mm"] or merged["y_mm"]:
            bucket[key] = merged
            result = merged
        else:
            bucket.pop(key, None)
            result = None
    boxes[kind] = bucket
    layout["image_box"] = boxes
    _write(exam, layout)
    return result


def set_image_position(exam: PrintExam, public_id: str, position: str) -> str:
    item = (
        PrintExamItem.objects.filter(exam=exam, question__public_id=public_id)
        .select_related("question")
        .first()
    )
    if item is None:
        raise ValueError("Soru bu kitapçıkta yok.")
    pos = "above" if (position or "").strip().lower() == "above" else "below"
    item.question.stem_image_position = pos
    item.question.save(update_fields=["stem_image_position"])
    return pos


def set_image_text(
    exam: PrintExam, public_id: str, stem: str, stem_below: str
) -> dict[str, str]:
    item = (
        PrintExamItem.objects.filter(exam=exam, question__public_id=public_id)
        .select_related("question")
        .first()
    )
    if item is None:
        raise ValueError("Soru bu kitapçıkta yok.")
    top = (stem or "").strip()
    bot = (stem_below or "").strip()
    if not top and not bot:
        raise ValueError("Görselin üstüne veya altına en az bir metin yazın.")
    q = item.question
    q.stem = top
    q.stem_below = bot
    fields = ["stem", "stem_below"]
    if bot:
        q.stem_image_position = "below"
        fields.append("stem_image_position")
    q.save(update_fields=fields)
    return {"stem": top, "stem_below": bot}
