"""Kitapçık soru sırası ve küçük dikey kaydırma."""

from __future__ import annotations

from content.models import PrintExam, PrintExamItem

NUDGE_MIN_MM = -8.0
NUDGE_MAX_MM = 12.0
NUDGE_STEP_MM = 1.0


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
    if kind == "A":
        replace_questions_preserving_key(exam, rebuilt)
    else:
        layout = _store(exam)
        layout["b_order"] = rebuilt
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
