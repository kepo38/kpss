"""Optik form okuma — Pillow, fiducial köşeler, perspektif, kabarcık doluluk."""

from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageDraw, ImageOps, ImageStat

from .constants import OMR_PX_PER_MM, PAGE_H_MM, PAGE_W_MM
from .omr_form import (
    BUBBLE_R_MM,
    booklet_kind_centers,
    build_bubble_layout,
    fiducials,
)

CANON_W = int(PAGE_W_MM * OMR_PX_PER_MM)
CANON_H = int(PAGE_H_MM * OMR_PX_PER_MM)
FILL_THRESHOLD = 0.38
AMBIGUOUS_GAP = 0.08


def _otsu(im: Image.Image) -> int:
    hist = im.histogram()[:256]
    total = sum(hist) or 1
    sum_all = sum(i * hist[i] for i in range(256))
    sum_b = 0
    w_b = 0
    best = 0.0
    thresh = 128
    for i in range(256):
        w_b += hist[i]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += i * hist[i]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best:
            best = var
            thresh = i
    return thresh


def _binary(im: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(im)
    t = _otsu(gray)
    return gray.point(lambda p, cut=t: 0 if p < cut else 255, mode="1")


def _dark_blobs(bw: Image.Image) -> list[tuple[float, float, float, float, int]]:
    """Siyah bağlı bileşenler: (cx, cy, bw, bh, area) — küçük tuvalde."""
    w, h = bw.size
    target = 420
    scale = min(1.0, target / max(w, h))
    if scale < 1:
        small = bw.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.NEAREST)
        inv = 1.0 / scale
    else:
        small = bw
        inv = 1.0
    sw, sh = small.size
    px = small.load()
    seen = bytearray(sw * sh)
    blobs: list[tuple[float, float, float, float, int]] = []

    def idx(x: int, y: int) -> int:
        return y * sw + x

    for y in range(sh):
        for x in range(sw):
            if seen[idx(x, y)] or px[x, y] != 0:
                continue
            stack = [(x, y)]
            seen[idx(x, y)] = 1
            minx = maxx = x
            miny = maxy = y
            area = 0
            while stack:
                cx, cy = stack.pop()
                area += 1
                if cx < minx:
                    minx = cx
                if cx > maxx:
                    maxx = cx
                if cy < miny:
                    miny = cy
                if cy > maxy:
                    maxy = cy
                for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                    if nx < 0 or ny < 0 or nx >= sw or ny >= sh:
                        continue
                    i = idx(nx, ny)
                    if seen[i] or px[nx, ny] != 0:
                        continue
                    seen[i] = 1
                    stack.append((nx, ny))
            bwdt = maxx - minx + 1
            bhgt = maxy - miny + 1
            blobs.append(
                (
                    (minx + maxx) * 0.5 * inv,
                    (miny + maxy) * 0.5 * inv,
                    bwdt * inv,
                    bhgt * inv,
                    area,
                )
            )
    return blobs


def _find_fiducials(bw: Image.Image) -> list[tuple[float, float]]:
    w, h = bw.size
    page = w * h
    blobs = []
    for cx, cy, bwdt, bhgt, area in _dark_blobs(bw):
        if bwdt < 4 or bhgt < 4:
            continue
        ratio = bwdt / bhgt if bhgt else 0
        if ratio < 0.55 or ratio > 1.8:
            continue
        frac = (bwdt * bhgt) / page
        if frac < 0.00015 or frac > 0.03:
            continue
        blobs.append((cx, cy, bwdt * bhgt))
    if len(blobs) < 4:
        return [
            (w * 0.04, h * 0.03),
            (w * 0.96, h * 0.03),
            (w * 0.04, h * 0.97),
            (w * 0.96, h * 0.97),
        ]
    corners = [
        (0.0, 0.0),
        (float(w), 0.0),
        (0.0, float(h)),
        (float(w), float(h)),
    ]
    used: set[int] = set()
    found: list[tuple[float, float]] = []
    for tx, ty in corners:
        best_i = None
        best_d = None
        for i, (cx, cy, _area) in enumerate(blobs):
            if i in used:
                continue
            d = (cx - tx) ** 2 + (cy - ty) ** 2
            if best_d is None or d < best_d:
                best_d = d
                best_i = i
        assert best_i is not None
        used.add(best_i)
        found.append((blobs[best_i][0], blobs[best_i][1]))
    return found


def _solve8(a: list[list[float]], b: list[float]) -> list[float]:
    n = 8
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        div = m[col][col] or 1e-12
        for j in range(col, n + 1):
            m[col][j] /= div
        for row in range(n):
            if row == col:
                continue
            factor = m[row][col]
            for j in range(col, n + 1):
                m[row][j] -= factor * m[col][j]
    return [m[i][n] for i in range(n)]


def _perspective_coeffs(
    src: list[tuple[float, float]], dst: list[tuple[float, float]]
) -> list[float]:
    a: list[list[float]] = []
    b: list[float] = []
    for (x, y), (u, v) in zip(src, dst):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        b.append(u)
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        b.append(v)
    return _solve8(a, b)


def _warp_to_canonical(photo: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(photo.convert("RGB"))
    if gray.size == (CANON_W, CANON_H):
        return gray
    probe = gray
    if max(probe.size) > 1400:
        probe = probe.copy()
        probe.thumbnail((1400, 1400), Image.Resampling.BILINEAR)
    bw = _binary(probe)
    sx = gray.size[0] / probe.size[0]
    sy = gray.size[1] / probe.size[1]
    src = [(x * sx, y * sy) for x, y in _find_fiducials(bw)]
    fids = fiducials()
    dst = [(f.cx * OMR_PX_PER_MM, f.cy * OMR_PX_PER_MM) for f in fids]
    coeffs = _perspective_coeffs(dst, src)
    return gray.transform(
        (CANON_W, CANON_H),
        Image.Transform.PERSPECTIVE,
        coeffs,
        resample=Image.Resampling.BILINEAR,
    )


def _fill_ratio(im: Image.Image, x_mm: float, y_mm: float, r_mm: float = BUBBLE_R_MM) -> float:
    r = r_mm * OMR_PX_PER_MM * 0.72
    cx = x_mm * OMR_PX_PER_MM
    cy = y_mm * OMR_PX_PER_MM
    box = (int(cx - r), int(cy - r), int(cx + r), int(cy + r))
    crop = im.crop(box)
    if crop.size[0] < 2 or crop.size[1] < 2:
        return 0.0
    stat = ImageStat.Stat(ImageOps.grayscale(crop))
    mean = stat.mean[0]
    return max(0.0, min(1.0, (180 - mean) / 180))


def _pick_option(scores: dict[str, float]) -> str:
    if not scores:
        return ""
    ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_k, best_v = ordered[0]
    second = ordered[1][1] if len(ordered) > 1 else 0.0
    if best_v < FILL_THRESHOLD:
        return ""
    if best_v - second < AMBIGUOUS_GAP:
        return ""
    return best_k


def read_optical_form(
    image: Image.Image,
    *,
    question_count: int,
    groups: list[tuple[str, list[int]]] | None = None,
) -> dict:
    """Fotoğraftan cevap haritası. Okul no baloncukları formda yok."""
    canon = _warp_to_canonical(image)
    layout = build_bubble_layout(question_count, groups)
    answers: dict[str, str] = {}
    for n, opts in layout.centers.items():
        scores = {
            letter: _fill_ratio(canon, x, y, layout.radius)
            for letter, (x, y) in opts.items()
        }
        picked = _pick_option(scores)
        if picked:
            answers[str(n)] = picked
    kind_scores = {
        letter: _fill_ratio(canon, x, y, 2.5)
        for letter, (x, y) in booklet_kind_centers().items()
    }
    booklet_kind = _pick_option(kind_scores)
    return {"answers": answers, "student_no": "", "booklet_kind": booklet_kind}


def render_canonical_form_png(
    *,
    question_count: int,
    filled: dict[int, str] | None = None,
    student_no: str = "",
    groups: list[tuple[str, list[int]]] | None = None,
    booklet_kind: str = "",
) -> Image.Image:
    """Test için dolu form (fiducial + kabarcık) — gerçek baskının sade modeli."""
    im = Image.new("L", (CANON_W, CANON_H), 255)
    draw = ImageDraw.Draw(im)
    for fid in fiducials():
        x0 = fid.x * OMR_PX_PER_MM
        y0 = fid.y * OMR_PX_PER_MM
        s = fid.size * OMR_PX_PER_MM
        draw.rectangle([x0, y0, x0 + s, y0 + s], fill=0)
    layout = build_bubble_layout(question_count, groups)
    r = layout.radius * OMR_PX_PER_MM
    filled = filled or {}
    for n, opts in layout.centers.items():
        mark = (filled.get(n) or "").upper()
        for letter, (x, y) in opts.items():
            cx, cy = x * OMR_PX_PER_MM, y * OMR_PX_PER_MM
            box = [cx - r, cy - r, cx + r, cy + r]
            if letter == mark:
                draw.ellipse(box, fill=0)
            else:
                draw.ellipse(box, outline=0, width=3)
    marked = (booklet_kind or "").strip().upper()
    for letter, (x, y) in booklet_kind_centers().items():
        cx, cy = x * OMR_PX_PER_MM, y * OMR_PX_PER_MM
        box = [cx - r, cy - r, cx + r, cy + r]
        if letter == marked:
            draw.ellipse(box, fill=0)
        else:
            draw.ellipse(box, outline=0, width=3)
    return im


def png_bytes(im: Image.Image) -> bytes:
    buf = BytesIO()
    im.convert("L").save(buf, format="PNG")
    return buf.getvalue()
