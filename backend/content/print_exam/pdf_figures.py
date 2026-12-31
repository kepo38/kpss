"""Sorudaki harita, kroki ve şekli sayfadan kırpıp soruya bağlar."""

from __future__ import annotations

from .pdf_chunks import crop_page_png

_FIGURE_HINT = (
    "yukarıdaki",
    "yukarıda",
    "şekilde",
    "sekilde",
    "şekil",
    "sekil",
    "şeklide",
    "simetri",
    "aşağıda verilen",
    "görselde",
    "gorselde",
    "görsel",
    "gorsel",
    "harita",
    "haritada",
    "kroki",
    "tabloda",
    "tablo",
    "tablosu",
    "şema",
    "sema",
    "örüntü",
    "oruntu",
    "aşağıdaki gibi",
    "deneyde",
    "gösterilmektedir",
    "gösterilmiştir",
)


def needs_figure(row: dict) -> bool:
    if row.get("gorsel_kutu"):
        return True
    blob = " ".join(
        [str(row.get("stem") or ""), *[str(v) for v in (row.get("options") or {}).values()]]
    ).casefold()
    return any(hint in blob for hint in _FIGURE_HINT)


def options_need_images(row: dict) -> bool:
    opts = row.get("options") or {}
    marks = [str(opts.get(letter) or "").strip() for letter in "ABCD"]
    if marks and all(item in {"", "...", "…", ".", "-"} for item in marks):
        return True
    boxes = row.get("sik_kutulari") or {}
    if isinstance(boxes, dict) and any(boxes.get(letter) for letter in "ABCD"):
        return True
    stem = str(row.get("stem") or "").casefold()
    short = marks and all(1 <= len(item) <= 8 and " " not in item for item in marks)
    return bool(short and "simetri" in stem)


def _box(raw) -> list[float]:
    if isinstance(raw, dict):
        raw = raw.get("kutu") or raw.get("bbox") or []
    if not isinstance(raw, (list, tuple)) or len(raw) < 4:
        return []
    try:
        return [float(v) for v in raw[:4]]
    except (TypeError, ValueError):
        return []


def _fitz():
    try:
        import fitz
    except ImportError:
        return None
    return fitz


def _norm_box(page, box: list[float]):
    fitz = _fitz()
    nums = [float(v) for v in box[:4]]
    if max(nums) > 1.5:
        nums = [v / 1000.0 for v in nums]
    x, y, w, h = nums
    if w > 1 or h > 1 or x + w > 1.05 or y + h > 1.05:
        ymin, xmin, ymax, xmax = nums
        x, y, w, h = xmin, ymin, max(0.01, xmax - xmin), max(0.01, ymax - ymin)
    rect = page.rect
    return fitz.Rect(x * rect.width, y * rect.height, (x + w) * rect.width, (y + h) * rect.height)


def _box_from_rect(page, rect) -> list[float]:
    box = page.rect
    return [
        max(0.0, rect.x0 / box.width),
        max(0.0, rect.y0 / box.height),
        max(0.02, (rect.x1 - rect.x0) / box.width),
        max(0.02, (rect.y1 - rect.y0) / box.height),
    ]


def _clip_text(page, rect) -> str:
    try:
        return (page.get_textbox(rect) or "").strip()
    except Exception:
        return ""


def _looks_like_neighbor(text: str, stem: str) -> bool:
    blob = " ".join((text or "").split())
    if len(blob) < 24:
        return False
    head = " ".join((stem or "").split())[:28].casefold()
    folded = blob.casefold()
    if head and head in folded:
        return False
    letters = sum(folded.count(mark) for mark in ("a)", "b)", "c)", "d)"))
    if letters >= 2:
        return True
    words = [w for w in folded.replace("?", " ").split() if len(w) >= 4]
    stem_words = set(" ".join((stem or "").split()).casefold().split())
    foreign = [w for w in words if w not in stem_words]
    return len(blob) > 70 and len(foreign) >= 6


def _candidates(page) -> list:
    fitz = _fitz()
    found = []
    for info in page.get_image_info():
        rect = fitz.Rect(info.get("bbox") or (0, 0, 0, 0))
        if rect.width >= 36 and rect.height >= 28:
            found.append(rect)
    draws = []
    for item in page.get_drawings():
        rect = item.get("rect")
        if not rect:
            continue
        rect = fitz.Rect(rect)
        if rect.width < 1:
            rect.x1 = rect.x0 + 1.2
        if rect.height < 1:
            rect.y1 = rect.y0 + 1.2
        if max(rect.width, rect.height) < 6:
            continue
        if rect.width > page.rect.width * 0.75 and rect.height < 3:
            continue
        if rect.height > page.rect.height * 0.75 and rect.width < 3:
            continue
        draws.append(rect)
    def _near(a, b) -> bool:
        return not (
            a.x1 + 16 < b.x0
            or b.x1 + 16 < a.x0
            or a.y1 + 16 < b.y0
            or b.y1 + 16 < a.y0
        )

    merged: list = []
    for rect in draws:
        hit = [prev for prev in merged if _near(prev, rect)]
        if not hit:
            merged.append(fitz.Rect(rect))
            continue
        box = fitz.Rect(rect)
        for prev in hit:
            box |= prev
            merged.remove(prev)
        merged.append(box)
    boxed = []
    for rect in merged:
        pad = fitz.Rect(rect.x0 - 10, rect.y0 - 10, rect.x1 + 10, rect.y1 + 10) & page.rect
        if pad.width >= 36 and pad.height >= 28:
            boxed.append(pad)
    boxed.sort(key=lambda r: (r.y0, r.x0))
    grouped: list = []
    for rect in boxed:
        if (
            grouped
            and abs(rect.y0 - grouped[-1].y0) < 12
            and rect.x0 <= grouped[-1].x1 + 56
            and rect.height < 70
        ):
            grouped[-1] |= rect
        else:
            grouped.append(fitz.Rect(rect))
    for rect in grouped:
        if rect.width >= 48 and rect.height >= 36:
            found.append(rect)
    outer = []
    for i, rect in enumerate(found):
        inside = False
        for j, other in enumerate(found):
            if i == j:
                continue
            if other.contains(rect) and (other.width * other.height) > (rect.width * rect.height) * 1.2:
                inside = True
                break
        if not inside:
            outer.append(rect)
    return outer


def _anchor(page, row: dict):
    import re

    stem = " ".join(str(row.get("stem") or "").split())
    for size in (36, 24, 16):
        snippet = stem[:size].strip()
        if len(snippet) < 12:
            continue
        hits = page.search_for(snippet)
        if hits:
            return hits[0]
    words = re.findall(r"[0-9A-Za-zÇĞİÖŞÜçğıöşü]{4,}", stem)
    for i in range(max(0, len(words) - 2)):
        phrase = " ".join(words[i : i + 3])
        if len(phrase) < 12:
            continue
        hits = page.search_for(phrase)
        if len(hits) == 1:
            return hits[0]
    number = row.get("soru_no")
    if isinstance(number, int) and number > 0:
        hits = page.search_for(f"{number}.")
        if len(hits) == 1:
            return hits[0]
    return None


def _pick(anchor, candidates: list, used: set[int], band: tuple[float, float] | None = None):
    if anchor is None or not candidates:
        return None
    best = None
    best_score = 10**9
    mid_x = (anchor.x0 + anchor.x1) / 2
    for i, rect in enumerate(candidates):
        if i in used:
            continue
        cx = (rect.x0 + rect.x1) / 2
        if abs(cx - mid_x) > 220 and abs(rect.x0 - anchor.x0) > 180:
            continue
        cy = (rect.y0 + rect.y1) / 2
        if band and not (band[0] <= cy <= band[1]):
            continue
        score = abs(cy - anchor.y0) + abs(cx - mid_x) * 0.4
        if cy + 8 < anchor.y0:
            score += 12
        if score < best_score:
            best_score = score
            best = i
    if best is None or best_score > 280:
        return None
    return best


def _band_for(anchor, anchors: list, page) -> tuple[float, float] | None:
    if anchor is None:
        return None
    y0 = 36.0
    y1 = page.rect.y1 - 28
    for other in anchors:
        if other is None or other is anchor:
            continue
        if not _same_column(anchor, other):
            continue
        if other.y0 < anchor.y0 - 8:
            y0 = max(y0, other.y1 + 2)
        elif other.y0 > anchor.y0 + 8:
            y1 = min(y1, other.y0 - 2)
    return (y0, y1)


def _trim_outer_sentences(page, rect):
    """Şekil kutusunun dışındaki soru cümlesini kırpımdan çıkarır."""
    fitz = _fitz()
    y0, y1 = rect.y0, rect.y1
    try:
        blocks = page.get_text("blocks") or []
    except Exception:
        return rect
    for block in blocks:
        if len(block) < 5:
            continue
        text = " ".join(str(block[4] or "").split())
        if len(text) < 18 or " " not in text:
            continue
        piece = fitz.Rect(block[0], block[1], block[2], block[3])
        if not rect.intersects(piece):
            continue
        overlap = rect & piece
        cover = (overlap.width * overlap.height) / max(1.0, piece.width * piece.height)
        if cover >= 0.45 and len(text) < 90 and "a)" not in text.casefold():
            continue
        mid = (piece.y0 + piece.y1) / 2
        if mid < rect.y0 + 8:
            y0 = max(y0, piece.y1 + 2)
        elif mid > rect.y1 - 8:
            y1 = min(y1, piece.y0 - 2)
    x0, x1 = rect.x0, rect.x1
    for block in blocks:
        if len(block) < 5:
            continue
        text = " ".join(str(block[4] or "").split())
        if len(text) < 18 or " " not in text:
            continue
        piece = fitz.Rect(block[0], block[1], block[2], block[3])
        if not fitz.Rect(x0, y0, x1, y1).intersects(piece):
            continue
        box_now = fitz.Rect(x0, y0, x1, y1)
        overlap = box_now & piece
        cover = (overlap.width * overlap.height) / max(1.0, piece.width * piece.height)
        if cover >= 0.45 and len(text) < 90 and "a)" not in text.casefold():
            continue
        mid_x = (piece.x0 + piece.x1) / 2
        if mid_x > x0 + (x1 - x0) * 0.62:
            x1 = min(x1, piece.x0 - 2)
        elif mid_x < x0 + (x1 - x0) * 0.38:
            x0 = max(x0, piece.x1 + 2)
    if y1 - y0 < 16 or x1 - x0 < 24:
        return rect
    return fitz.Rect(x0, y0, x1, y1)


def _prefer_image(page, rect):
    """Kırpım bir fotoğrafın üstündeyse kutuyu o fotoğrafa indirger."""
    fitz = _fitz()
    hits = []
    for info in page.get_image_info():
        piece = fitz.Rect(info.get("bbox") or (0, 0, 0, 0))
        if piece.width < 36 or piece.height < 28:
            continue
        if rect.intersects(piece):
            hits.append(piece)
    if not hits:
        return rect
    box = fitz.Rect(hits[0])
    for piece in hits[1:]:
        box |= piece
    cover = (box & rect).get_area() if hasattr(box & rect, "get_area") else (box & rect).width * (box & rect).height
    area = max(1.0, rect.width * rect.height)
    if cover / area < 0.45:
        return rect
    return fitz.Rect(box.x0 - 2, box.y0 - 2, box.x1 + 2, box.y1 + 2) & page.rect


def _crop_rect(pdf: bytes, page_index: int, page, rect) -> bytes:
    tight = _trim_outer_sentences(page, _prefer_image(page, rect))
    return crop_page_png(pdf, page_index, _box_from_rect(page, tight), pad=0.002)


def _same_column(anchor, hit) -> bool:
    if anchor is None:
        return True
    mid_a = (anchor.x0 + anchor.x1) / 2
    mid_h = (hit.x0 + hit.x1) / 2
    return abs(mid_h - mid_a) < 180 or abs(hit.x0 - anchor.x0) < 160


def _band_has_figure(page, rect) -> bool:
    fitz = _fitz()
    for info in page.get_image_info():
        piece = fitz.Rect(info.get("bbox") or (0, 0, 0, 0))
        if rect.intersects(piece) and piece.width >= 24 and piece.height >= 16:
            return True
    for item in page.get_drawings():
        piece = item.get("rect")
        if not piece:
            continue
        piece = fitz.Rect(piece)
        if rect.intersects(piece) and piece.width * max(piece.height, 1) >= 80:
            return True
    return False


def _option_label_rects(page, anchor) -> list:
    """A) B) C) D) yanındaki görsel şık kutularını bulur."""
    fitz = _fitz()
    chosen = []
    floor = (anchor.y0 - 6) if anchor is not None else 0
    for letter in "ABCD":
        hits = [
            hit
            for hit in page.search_for(f"{letter})")
            if hit.y0 >= floor and _same_column(anchor, hit)
        ]
        if not hits:
            return []
        if chosen:
            prev = chosen[-1]
            hits = [hit for hit in hits if hit.y0 >= prev.y0 - 2 and hit.x0 >= prev.x0 - 40]
        if not hits:
            return []
        hits.sort(key=lambda hit: (hit.y0, hit.x0))
        chosen.append(hits[0])
    rects = []
    for i, label in enumerate(chosen):
        bottom = chosen[i + 1].y0 - 16 if i + 1 < len(chosen) else label.y1 + 28
        right = min(page.rect.x1 - 12, label.x0 + 210)
        band = fitz.Rect(label.x0 - 6, label.y0 - 4, right, max(label.y1 + 6, bottom))
        if not _band_has_figure(page, band):
            return []
        rects.append(band)
    return rects


def attach_row_figures(pdf: bytes, rows: list[dict]) -> list[str]:
    fitz = _fitz()
    missing = 0
    doc = None
    if fitz and pdf:
        try:
            doc = fitz.open(stream=pdf, filetype="pdf")
        except Exception:
            doc = None
    used_by_page: dict[int, set[int]] = {}
    cache: dict[int, list] = {}
    anchor_cache: dict[int, list] = {}
    try:
        page_rows: dict[int, list] = {}
        for row in rows:
            page_index = row.get("sayfa")
            if isinstance(page_index, int):
                page_rows.setdefault(page_index, []).append(row)
        for row in rows:
            page_index = row.get("sayfa")
            if not isinstance(page_index, int) or doc is None:
                if needs_figure(row) or options_need_images(row):
                    missing += 1
                continue
            if page_index < 0 or page_index >= doc.page_count:
                if needs_figure(row):
                    missing += 1
                continue
            page = doc[page_index]
            candidates = cache.setdefault(page_index, _candidates(page))
            used = used_by_page.setdefault(page_index, set())
            if page_index not in anchor_cache:
                anchor_cache[page_index] = [_anchor(page, item) for item in page_rows.get(page_index, [])]
            anchor = _anchor(page, row)
            band = _band_for(anchor, anchor_cache[page_index], page)
            stem = str(row.get("stem") or "")
            box = _box(row.get("gorsel_kutu"))
            png = b""
            if box:
                rect = _norm_box(page, box)
                text = _clip_text(page, rect)
                letters = sum(text.casefold().count(mark) for mark in ("a)", "b)", "c)", "d)"))
                if letters < 2 and (
                    not _looks_like_neighbor(text, stem) or _band_has_figure(page, rect)
                ):
                    png = crop_page_png(pdf, page_index, box, pad=0.004)
            if not png and (needs_figure(row) or box):
                skipped = set(used)
                for _ in range(len(candidates) or 1):
                    picked = _pick(anchor, candidates, skipped, band)
                    if picked is None:
                        break
                    text = _clip_text(page, candidates[picked])
                    letters = sum(text.casefold().count(mark) for mark in ("a)", "b)", "c)", "d)"))
                    if letters >= 2 or (
                        _looks_like_neighbor(text, stem) and not _band_has_figure(page, candidates[picked])
                    ):
                        skipped.add(picked)
                        continue
                    png = _crop_rect(pdf, page_index, page, candidates[picked])
                    if png:
                        used.add(picked)
                        break
                    skipped.add(picked)
            option_only = options_need_images(row) and "simetri" in stem.casefold()
            if png and not option_only:
                row["gorsel_png"] = png
            elif needs_figure(row) and not option_only:
                missing += 1
            elif png and option_only:
                row["gorsel_png"] = png
            boxes = row.get("sik_kutulari") or {}
            crops = {}
            if isinstance(boxes, dict):
                for letter in "ABCD":
                    piece = _box(boxes.get(letter))
                    if not piece:
                        continue
                    shot = crop_page_png(pdf, page_index, piece, pad=0.004)
                    if shot:
                        crops[letter] = shot
            word_opts = all(
                any(ch.isalpha() for ch in str((row.get("options") or {}).get(letter) or ""))
                and len(str((row.get("options") or {}).get(letter) or "").strip()) <= 28
                for letter in "ABCD"
            )
            if len(crops) < 4 and (options_need_images(row) or (word_opts and not needs_figure(row))):
                anchor = _anchor(page, row)
                labeled = _option_label_rects(page, anchor)
                if len(labeled) == 4:
                    for letter, rect in zip("ABCD", labeled):
                        shot = crop_page_png(pdf, page_index, _box_from_rect(page, rect), pad=0.004)
                        if shot:
                            crops[letter] = shot
                option_rects = [] if len(crops) == 4 else [
                    (i, rect)
                    for i, rect in enumerate(candidates)
                    if i not in used
                    and rect.width < page.rect.width * 0.42
                    and (anchor is None or rect.y0 >= anchor.y0 - 8)
                ]
                option_rects.sort(key=lambda item: (item[1].y0, item[1].x0))
                similar = option_rects[:4]
                widths = [rect.width for _, rect in similar]
                if len(similar) == 4 and max(widths) <= min(widths) * 1.35:
                    for letter, (i, rect) in zip("ABCD", option_rects[:4]):
                        shot = _crop_rect(pdf, page_index, page, rect)
                        if shot:
                            crops[letter] = shot
                            used.add(i)
            if crops:
                row["sik_png"] = crops
                if option_only and len(crops) == 4:
                    row.pop("gorsel_png", None)
            elif options_need_images(row):
                missing += 1
                if option_only and png:
                    row["gorsel_png"] = png
    finally:
        if doc is not None:
            doc.close()
    if not missing:
        return []
    return [f"{missing} sorunun şekli sayfadan kırpılamadı."]
