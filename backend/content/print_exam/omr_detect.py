"""Optik form fotoğrafını bulur, düzeltir ve kabarcık koyuluğunu ölçer."""

from __future__ import annotations

import math
from itertools import product
from statistics import median

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat

from .constants import OMR_PX_PER_MM as S
from .constants import PAGE_H_MM, PAGE_W_MM
from .omr_form import BOOKLET_BOX_TOP_MM, BOOKLET_MID_X_MM, CONTENT_RIGHT_MM, QR_SIZE_MM, fiducials

CANON_W = int(PAGE_W_MM * S)
CANON_H = int(PAGE_H_MM * S)
_FIDS = fiducials()
_SPAN_X = _FIDS[1].cx - _FIDS[0].cx
_SPAN_Y = _FIDS[2].cy - _FIDS[0].cy
_FID_RATIO = _FIDS[0].size / _SPAN_X
# Formda basılı dolu "Doğru" örneği ve karekod alanı: yönü belirler.
_SAMPLE = (BOOKLET_MID_X_MM + 8, BOOKLET_BOX_TOP_MM + 22.4)
_QR = (CONTENT_RIGHT_MM - QR_SIZE_MM - 0.6 + 4, 28.0, CONTENT_RIGHT_MM - 4.6, 45.0)


def to_gray(photo: Image.Image) -> Image.Image:
    """Telefon yönünü düzeltir; pembe baskıyı açıp kurşun kalemi koyu bırakır."""
    photo = ImageOps.exif_transpose(photo)
    if photo.mode in ("RGBA", "LA", "P"):
        rgba = photo.convert("RGBA")
        base = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        photo = Image.alpha_composite(base, rgba)
    rgb = photo.convert("RGB")
    return Image.blend(ImageOps.grayscale(rgb), rgb.getchannel("R"), 0.5)


def _flatten(gray: Image.Image) -> Image.Image:
    """Gölge ve ışık farkını giderir; kâğıt ~255 olur."""
    w, h = gray.size
    k = 160 / max(w, h)
    small = gray.resize((max(1, int(w * k)), max(1, int(h * k))), Image.Resampling.BOX)
    bg = small.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.GaussianBlur(6))
    bg = bg.resize((w, h), Image.Resampling.BILINEAR)
    return ImageChops.add(gray, ImageChops.invert(bg))


def _candidates(blobs, scale):
    out = []
    for cx, cy, bw, bh, area in blobs:
        if bw * scale < 4 or bh * scale < 4:
            continue
        if not 0.6 <= bw / bh <= 1.65:
            continue
        if area / (bw * bh * scale * scale) < 0.5:
            continue
        out.append((cx, cy, math.sqrt(area) / scale))
    return out


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _quad_score(q):
    """q: saat yönünde 4 köşe. Uygunsa puan, değilse None."""
    sides = [_dist(q[i], q[(i + 1) % 4]) for i in range(4)]
    if min(sides) <= 0:
        return None
    cross = []
    for i in range(4):
        a, b, c = q[i], q[(i + 1) % 4], q[(i + 2) % 4]
        cross.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
    if min(cross) <= 0:
        return None
    if min(sides[0], sides[2]) / max(sides[0], sides[2]) < 0.65:
        return None
    if min(sides[1], sides[3]) / max(sides[1], sides[3]) < 0.65:
        return None
    x, y = (sides[0] + sides[2]) / 2, (sides[1] + sides[3]) / 2
    short, long_ = min(x, y), max(x, y)
    aspect = long_ / short / (_SPAN_Y / _SPAN_X)
    if not 0.78 <= aspect <= 1.28:
        return None
    sizes = [p[2] for p in q]
    if max(sizes) / min(sizes) > 1.8:
        return None
    ratio = (sum(sizes) / 4) / short / _FID_RATIO
    if not 0.65 <= ratio <= 1.4:
        return None
    return short * long_ * (1 - min(0.8, abs(1 - ratio) + abs(1 - aspect)))


def find_corners(blobs, scale):
    """Dört köşe karesi (saat yönü) ya da None."""
    cands = sorted(_candidates(blobs, scale), key=lambda c: -c[2])[:40]
    if len(cands) < 4:
        return None
    best, best_score = None, 0
    # Köşe kareleri benzer boydadır; her boy grubunda ayrı ara.
    tried = set()
    for ref in cands[:12]:
        group = tuple(c for c in cands if ref[2] / 1.8 <= c[2] <= ref[2] * 1.8)
        if len(group) < 4 or group in tried:
            continue
        tried.add(group)
        mx = (min(c[0] for c in group) + max(c[0] for c in group)) / 2
        my = (min(c[1] for c in group) + max(c[1] for c in group)) / 2
        quads = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            part = [c for c in group if (c[0] - mx) * sx > 0 and (c[1] - my) * sy > 0]
            part.sort(key=lambda c: -((c[0] - mx) * sx + (c[1] - my) * sy))
            quads.append(part[:4])
        for combo in product(*quads):
            score = _quad_score(combo)
            if score and score > best_score:
                best, best_score = combo, score
    return [(p[0], p[1]) for p in best] if best else None


def _box(x, y, r):
    return (int((x - r) * S), int((y - r) * S), int((x + r) * S), int((y + r) * S))


def _mean(im, x, y, r):
    return ImageStat.Stat(im.crop(_box(x, y, r))).mean[0]


def _paper(im, x, y, r):
    """Çevredeki açık ton (90. yüzdelik)."""
    hist = im.crop(_box(x, y, r)).resize((24, 24), Image.Resampling.BOX).histogram()
    need, acc = 24 * 24 * 0.1, 0
    for v in range(255, -1, -1):
        acc += hist[v]
        if acc >= need:
            return max(v, 1)
    return 255


def darkness(im, x, y, r, paper=None):
    paper = paper or _paper(im, x, y, r * 4)
    return max(0.0, min(1.0, 1 - _mean(im, x, y, r) / paper))


def _corners_ok(canon):
    for f in _FIDS:
        paper = _paper(canon, f.cx, f.cy, 9)
        if darkness(canon, f.cx, f.cy, 3.2, paper) < 0.3:
            return False
        for dx, dy in ((7.5, 0), (-7.5, 0), (0, 7.5), (0, -7.5)):
            if darkness(canon, f.cx + dx, f.cy + dy, 1.0, paper) > 0.35:
                return False
    return True


def _upright_score(canon):
    sample = darkness(canon, *_SAMPLE, 1.4)
    qr = ImageStat.Stat(canon.crop(tuple(int(v * S) for v in _QR)))
    texture = qr.stddev[0] / max(qr.mean[0], 1)
    return sample + min(texture, 0.8)


def locate(photo, dark_blobs, otsu, coeffs):
    """Düzeltilmiş tuval; form bulunamazsa None."""
    gray = to_gray(photo)
    gray.thumbnail((3000, 3000), Image.Resampling.BILINEAR)
    probe = gray.copy()
    probe.thumbnail((1000, 1000), Image.Resampling.BILINEAR)
    flat = _flatten(probe)
    cut = min(max(otsu(flat), 90), 170)
    bw = flat.point(lambda p: 0 if p < cut else 255)
    quad = find_corners(dark_blobs(bw), min(1.0, 420 / max(bw.size)))
    if quad is None:
        return None
    sx, sy = gray.size[0] / probe.size[0], gray.size[1] / probe.size[1]
    quad = [(x * sx, y * sy) for x, y in quad]
    # Hedef sıra: sol üst, sağ üst, sağ alt, sol alt.
    dst = [(_FIDS[i].cx * S, _FIDS[i].cy * S) for i in (0, 1, 3, 2)]
    first = 0 if _dist(quad[0], quad[1]) <= _dist(quad[1], quad[2]) else 1
    options = []
    for turn in (first, first + 2):
        src = [quad[(turn + i) % 4] for i in range(4)]
        canon = gray.transform(
            (CANON_W, CANON_H), Image.Transform.PERSPECTIVE, coeffs(dst, src),
            resample=Image.Resampling.BILINEAR, fillcolor=255,
        )
        if _corners_ok(canon):
            options.append((_upright_score(canon), canon))
    if not options:
        return None
    if len(options) == 2 and options[1][0] > options[0][0] + 0.35:
        return options[1][1]
    return options[0][1]


def row_scores(canon, centers, radius):
    pts = list(centers.values())
    mx = sum(p[0] for p in pts) / len(pts)
    span = max(p[0] for p in pts) - min(p[0] for p in pts)
    paper = _paper(canon, mx, pts[0][1], max(span / 2 + 4, 8))
    return {k: darkness(canon, x, y, radius * 0.62, paper) for k, (x, y) in centers.items()}


def pick_all(rows):
    """Formun kendi boş kabarcık düzeyine göre işaretleri seçer."""
    values = sorted(v for row in rows.values() for v in row.values())
    if not values:
        return {}
    base = median(values)
    limit = max(0.16, base + 0.13)
    out = {}
    for n, row in rows.items():
        letter = pick(row, limit)
        if letter:
            out[n] = letter
    return out


def pick(row, limit=0.2):
    ranked = sorted(row.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] < limit:
        return ""
    if len(ranked) > 1:
        best, second = ranked[0][1], ranked[1][1]
        if best - second < 0.1 or (second >= limit and second > best * 0.7):
            return ""
    return ranked[0][0]
