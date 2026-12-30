"""Sayfa tasarrufu — aynı ders içindeki soruları sütun yüksekliğine göre otomatik yerleştirir."""

from __future__ import annotations

import hashlib
import math
from typing import Iterable

from content.models import PrintExam, PrintExamItem, Question

from .constants import OPTION_SET

DEFAULT_COL_HEIGHT_MM = 248.0
DEFAULT_GAP_MM = 6.0


def order_signature(public_ids: Iterable[str]) -> str:
    joined = ",".join(str(pid or "").strip() for pid in public_ids if str(pid or "").strip())
    if not joined:
        return ""
    return hashlib.sha1(f"v2:{joined}".encode("utf-8")).hexdigest()[:12]


def estimate_question_height_mm(question: Question) -> float:
    """Sunucu tarafı yaklaşık soru yüksekliği (mm); tarayıcı ölçümü yoksa kullanılır."""
    from .booklet import option_layout

    def _text_lines(text: str, chars_per_line: int = 44) -> float:
        raw = (text or "").strip()
        if not raw:
            return 0.0
        total = 0.0
        for line in raw.splitlines():
            s = line.strip()
            if not s:
                total += 0.85
            else:
                total += max(1, math.ceil(len(s) / chars_per_line))
        return total

    h = 4.0  # üst/alt iç boşluk
    if question.scenario_id and getattr(question, "scenario", None):
        h += _text_lines(question.scenario.stem, 44) * 5.1 + 3.0
    h += _text_lines(question.stem or "", 44) * 5.2
    if getattr(question, "stem_below", ""):
        h += _text_lines(question.stem_below, 44) * 5.2 + 2.0

    if question.image:
        img_h = 54.0
        try:
            w = getattr(question.image, "width", 0) or 0
            ih = getattr(question.image, "height", 0) or 0
            if w > 0 and ih > 0:
                img_h = min(78.0, max(24.0, 82.0 * (ih / w)))
        except Exception:
            img_h = 54.0
        h += img_h + 3.5

    if (question.figure_svg or "").strip():
        h += 46.0
    if question.map_template:
        h += 50.0

    opt_texts = [
        getattr(question, f"option_{letter.lower()}", "") or ""
        for letter in "ABCD"
    ]
    non_empty = [t for t in opt_texts if t.strip()]
    if question.options_are_images:
        h += 38.0
    elif non_empty:
        mode = option_layout(opt_texts, visual=False)
        if mode == "row":
            h += 8.0
        elif mode == "grid":
            max_lines = max(_text_lines(t, 19) for t in non_empty)
            h += max_lines * 5.1 * 2 + 4.5
        else:
            h += sum(_text_lines(t, 38) * 5.1 + 1.4 for t in non_empty) + 2.0
    return round(max(18.0, h), 2)


def _group_units(
    questions: list[Question],
    heights_by_id: dict[str, float] | None,
    gap: float,
) -> list[dict]:
    """Aynı senaryoya (ortak metin) bağlı ardışık soruları bölünmez birim yapar."""
    units: list[dict] = []
    i = 0
    while i < len(questions):
        q = questions[i]
        sid = q.scenario_id
        group = [q]
        if sid:
            j = i + 1
            while j < len(questions) and questions[j].scenario_id == sid:
                group.append(questions[j])
                j += 1
            i = j
        else:
            i += 1
        total_h = 0.0
        for idx, member in enumerate(group):
            mh = None
            if heights_by_id is not None:
                raw = heights_by_id.get(member.public_id)
                if raw is not None and raw > 0:
                    mh = float(raw)
            if mh is None:
                mh = estimate_question_height_mm(member)
            total_h += mh + (gap if idx > 0 else 0.0)
        units.append(
            {
                "ids": [m.public_id for m in group],
                "height": total_h,
                "orig": len(units),
            }
        )
    return units


def _score_order(units: list[dict], limit: float, gap: float) -> tuple[int, int, float]:
    """Sırayı gerçek 2 sütunlu akışla simüle eder: (sayfa_sayısı, sütun_sayısı, son_dış_boşluk)."""
    if not units:
        return (0, 0, 0.0)
    cols: list[float] = []
    cur = 0.0
    for u in units:
        h = u["height"]
        # Önizleme, tam sayfa kaplayan soruyu iki sütun yüksekliğiyle bildirir.
        if len(u["ids"]) == 1 and h >= limit * 2:
            if cur > 0.0:
                cols.append(cur)
                cur = 0.0
            if len(cols) % 2:
                cols.append(0.0)
            cols.extend([limit, limit])
            continue
        if cur == 0.0:
            cur = h
        elif cur + gap + h <= limit:
            cur += gap + h
        else:
            cols.append(cur)
            cur = h
    if cur > 0.0:
        cols.append(cur)
    num_cols = len(cols)
    num_pages = (num_cols + 1) // 2
    waste = sum(max(0.0, limit - used) for used in cols[:-1])
    return (num_pages, num_cols, round(waste, 2))


def _sequential_fill(units: list[dict], limit: float, gap: float) -> list[dict]:
    """Özgün sırayı olabildiğince korur; yalnızca sıradaki soru sütuna sığmadığında boşluğa sığan ilk soruyu öne çeker."""
    remaining = list(units)
    ordered: list[dict] = []
    while remaining:
        first = remaining.pop(0)
        ordered.append(first)
        used = first["height"]
        while remaining:
            avail = limit - used - gap
            if avail <= 0:
                break
            if remaining[0]["height"] <= avail:
                pick = remaining.pop(0)
                ordered.append(pick)
                used += gap + pick["height"]
                continue
            fit_idx = -1
            for idx, cand in enumerate(remaining):
                if cand["height"] <= avail:
                    fit_idx = idx
                    break
            if fit_idx < 0:
                break
            pick = remaining.pop(fit_idx)
            ordered.append(pick)
            used += gap + pick["height"]
    return ordered


def _greedy_lookahead(units: list[dict], limit: float, gap: float) -> list[dict]:
    """Sırayı mümkün olduğunca koruyarak sütun sonundaki boşluğa sığan en uygun soruyu öne çeker."""
    remaining = list(units)
    ordered: list[dict] = []
    while remaining:
        first = remaining.pop(0)
        ordered.append(first)
        used = first["height"]
        while remaining:
            avail = limit - used - gap
            if avail <= 0:
                break
            best_idx = -1
            best_h = -1.0
            for idx, cand in enumerate(remaining):
                if cand["height"] <= avail and cand["height"] > best_h:
                    best_h = cand["height"]
                    best_idx = idx
            if best_idx < 0:
                break
            pick = remaining.pop(best_idx)
            ordered.append(pick)
            used += gap + pick["height"]
    return ordered


def _bin_pack_decreasing(
    units: list[dict], limit: float, gap: float, *, best_fit: bool
) -> list[dict]:
    """FFD / BFD ile sütun sayısını en aza indirir."""
    sorted_units = sorted(units, key=lambda u: (-u["height"], u["orig"]))
    bins: list[dict] = []
    for u in sorted_units:
        h = u["height"]
        target = None
        best_rem = None
        for b in bins:
            needed = h if not b["items"] else gap + h
            if b["used"] + needed <= limit:
                rem = limit - (b["used"] + needed)
                if not best_fit:
                    target = b
                    break
                if best_rem is None or rem < best_rem:
                    best_rem = rem
                    target = b
        if target is None:
            bins.append({"items": [u], "used": h})
        else:
            target["used"] += h if not target["items"] else gap + h
            target["items"].append(u)
    # Sütun içi soru sırasını mümkün olduğunca özgün sıraya yakın tut.
    bins.sort(key=lambda b: (-b["used"], min(it["orig"] for it in b["items"])))
    ordered: list[dict] = []
    for b in bins:
        ordered.extend(sorted(b["items"], key=lambda it: it["orig"]))
    return ordered


def optimize_subject_questions(
    questions: list[Question],
    *,
    heights_by_id: dict[str, float] | None = None,
    col_height: float | None = None,
    gap: float | None = None,
) -> tuple[list[str], bool]:
    """Aynı dersteki soruları daha az sütun/sayfaya sığdıracak sıraya sokar."""
    if len(questions) < 3:
        return [q.public_id for q in questions], False

    use_px = bool(heights_by_id and col_height and col_height > 100)
    limit = float(col_height) if use_px else DEFAULT_COL_HEIGHT_MM
    gap_val = float(gap) if (use_px and gap is not None and gap >= 0) else DEFAULT_GAP_MM
    units = _group_units(questions, heights_by_id if use_px else None, gap_val)
    if len(units) < 3:
        return [q.public_id for q in questions], False

    orig_score = _score_order(units, limit, gap_val)
    candidates = [
        _sequential_fill(units, limit, gap_val),
        _greedy_lookahead(units, limit, gap_val),
        _bin_pack_decreasing(units, limit, gap_val, best_fit=True),
        _bin_pack_decreasing(units, limit, gap_val, best_fit=False),
    ]

    best_units = units
    best_key = (orig_score[0], orig_score[1])
    for cand in candidates:
        score = _score_order(cand, limit, gap_val)
        key = (score[0], score[1])
        if key < best_key:
            best_key = key
            best_units = cand

    if best_key >= (orig_score[0], orig_score[1]):
        return [q.public_id for q in questions], False

    out_ids = [pid for u in best_units for pid in u["ids"]]
    orig_ids = [q.public_id for q in questions]
    return out_ids, out_ids != orig_ids


def optimize_exam_order(
    exam: PrintExam,
    kind: str = "A",
    *,
    heights_by_id: dict[str, float] | None = None,
    col_height: float | None = None,
    gap: float | None = None,
) -> tuple[list[str], bool]:
    """Denemedeki her dersi kendi içinde sayfa tasarrufu için sıralar ve kaydeder."""
    from .assemble import booklet_public_ids, replace_questions_preserving_key
    from .layout import _kind, _store, _write

    norm_kind = _kind(kind)
    current_ids = booklet_public_ids(exam, norm_kind)
    if not current_ids:
        return [], False

    items = list(
        PrintExamItem.objects.filter(exam=exam)
        .select_related("question", "question__topic__subject", "question__scenario")
    )
    by_pid = {item.question.public_id: item.question for item in items}

    # Ders sırasını koruyarak aynı dersin sorularını grupla.
    groups: list[tuple[str, list[Question]]] = []
    for pid in current_ids:
        q = by_pid.get(pid)
        if q is None:
            continue
        slug = q.topic.subject.slug
        if groups and groups[-1][0] == slug:
            groups[-1][1].append(q)
        else:
            groups.append((slug, [q]))

    rebuilt: list[str] = []
    any_changed = False
    for _slug, q_list in groups:
        new_ids, changed = optimize_subject_questions(
            q_list,
            heights_by_id=heights_by_id,
            col_height=col_height,
            gap=gap,
        )
        rebuilt.extend(new_ids)
        if changed:
            any_changed = True

    if any_changed:
        if norm_kind == "A":
            replace_questions_preserving_key(exam, rebuilt)
        else:
            layout = _store(exam)
            layout["b_order"] = rebuilt
            _write(exam, layout)

    layout = _store(exam)
    packed = layout.get("packed_sig")
    if not isinstance(packed, dict):
        packed = {}
    packed[norm_kind] = order_signature(rebuilt if any_changed else current_ids)
    layout["packed_sig"] = packed
    _write(exam, layout)
    return (rebuilt if any_changed else current_ids), any_changed
