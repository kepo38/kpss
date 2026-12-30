"""Optik form okuma — Pillow, fiducial köşeler, perspektif, kabarcık doluluk."""

from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageDraw

from . import omr_detect
from .constants import OMR_PX_PER_MM
from .omr_detect import CANON_H, CANON_W
from .omr_form import booklet_kind_centers, build_bubble_layout, fiducials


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


def read_optical_form(
    image: Image.Image,
    *,
    question_count: int,
    groups: list[tuple[str, list[int]]] | None = None,
) -> dict:
    """Fotoğraftan cevap haritası. Köşe kareleri yoksa `found` False döner."""
    canon = omr_detect.locate(image, _dark_blobs, _otsu, _perspective_coeffs)
    if canon is None:
        return {"answers": {}, "student_no": "", "booklet_kind": "", "found": False}
    layout = build_bubble_layout(question_count, groups)
    rows = {
        str(n): omr_detect.row_scores(canon, opts, layout.radius)
        for n, opts in layout.centers.items()
    }
    kind = omr_detect.pick(omr_detect.row_scores(canon, booklet_kind_centers(), 2.5), 0.25)
    return {
        "answers": omr_detect.pick_all(rows),
        "student_no": "",
        "booklet_kind": kind,
        "found": True,
    }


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
