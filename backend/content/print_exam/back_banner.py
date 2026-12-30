"""Arka kapaktaki ZirveYol İlkokul kurdelesi — 300 DPI tuvale vektörel çizilir."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BRAND = "ZİRVEYOL"
BRAND_SUB = "İLKOKUL"
TAGLINE = "HER AY 3'LÜ DENEME PAKETİ"

# 864×1152 tabanında çizim alanı; kurdele sayfanın ortasında durur.
_AREA = (112, 78, 752, 226)
_SS = 2  # kenar yumuşatma için üst örnekleme

_NAVY = ((0.0, (30, 74, 122)), (0.5, (14, 44, 82)), (1.0, (7, 26, 54)))
_NAVY_DARK = ((0.0, (12, 38, 72)), (1.0, (5, 20, 44)))
_GOLD = (
    (0.0, (255, 240, 184)),
    (0.35, (226, 180, 74)),
    (0.62, (176, 124, 34)),
    (1.0, (240, 204, 112)),
)
_GOLD_TEXT = ((0.0, (255, 244, 200)), (0.5, (246, 206, 112)), (1.0, (222, 166, 62)))
_WHITE = ((0.0, (255, 255, 255)), (1.0, (226, 236, 248)))

_HEAVY = ("seguibl.ttf", "ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")
_BOLD = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")


def _font(names, size):
    for root in (r"C:\Windows\Fonts", "/usr/share/fonts/truetype/dejavu"):
        for name in names:
            path = Path(root) / name
            if path.exists():
                return ImageFont.truetype(str(path), max(8, int(size)))
    return ImageFont.load_default()


def _gradient(size, stops):
    w, h = size
    col = Image.new("RGB", (1, max(1, h)))
    for y in range(col.size[1]):
        t = y / max(1, h - 1)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t <= t1:
                k = (t - t0) / ((t1 - t0) or 1)
                col.putpixel((0, y), tuple(round(a + (b - a) * k) for a, b in zip(c0, c1)))
                break
    return col.resize((max(1, w), max(1, h)))


class _Canvas:
    def __init__(self, scale):
        self.s = scale
        self.im = Image.new(
            "RGBA",
            (round((_AREA[2] - _AREA[0]) * scale), round((_AREA[3] - _AREA[1]) * scale)),
            (0, 0, 0, 0),
        )

    def pt(self, x, y):
        return ((x - _AREA[0]) * self.s, (y - _AREA[1]) * self.s)

    def box(self, x0, y0, x1, y1):
        return (*self.pt(x0, y0), *self.pt(x1, y1))

    def mask(self):
        m = Image.new("L", self.im.size, 0)
        return m, ImageDraw.Draw(m)

    def fill(self, mask, paint, opacity=1.0):
        bb = mask.getbbox()
        if not bb:
            return
        part = mask.crop(bb)
        if opacity < 1:
            part = part.point(lambda v: int(v * opacity))
        if isinstance(paint[0], tuple):
            layer = _gradient(part.size, paint)
        else:
            layer = Image.new("RGB", part.size, paint)
        layer = layer.convert("RGBA")
        layer.putalpha(part)
        self.im.alpha_composite(layer, bb[:2])

    def poly(self, points, paint, opacity=1.0):
        m, d = self.mask()
        d.polygon([self.pt(x, y) for x, y in points], fill=255)
        self.fill(m, paint, opacity)

    def rrect(self, x0, y0, x1, y1, r, paint, opacity=1.0):
        m, d = self.mask()
        d.rounded_rectangle(self.box(x0, y0, x1, y1), radius=r * self.s, fill=255)
        self.fill(m, paint, opacity)

    def shadow(self, x0, y0, x1, y1, r):
        m, d = self.mask()
        d.rounded_rectangle(self.box(x0, y0 + 4, x1, y1 + 4), radius=r * self.s, fill=255)
        self.fill(m.filter(ImageFilter.GaussianBlur(4 * self.s)), (8, 24, 48), 0.35)


def _text_width(font, text, track):
    return sum(font.getlength(c) for c in text) + track * (len(text) - 1)


def _text_mask(cv, font, text, x, baseline, track):
    m, d = cv.mask()
    for c in text:
        d.text((x, baseline), c, font=font, fill=255, anchor="ls")
        x += font.getlength(c) + track
    return m


def _cap(font):
    return -font.getbbox("H", anchor="ls")[1]


def _star(cv, cx, cy, r):
    k = r * 0.26
    cv.poly(
        [(cx, cy - r), (cx + k, cy - k), (cx + r, cy), (cx + k, cy + k),
         (cx, cy + r), (cx - k, cy + k), (cx - r, cy), (cx - k, cy - k)],
        _GOLD_TEXT,
    )


def _tail(cv, side):
    def mx(x):
        return x if side < 0 else 864 - x

    outer = [(128, 112), (214, 112), (214, 180), (128, 180), (150, 146)]
    inner = [(136, 116), (214, 116), (214, 176), (136, 176), (155.5, 146)]
    cv.poly([(mx(x), y) for x, y in outer], _GOLD)
    cv.poly([(mx(x), y) for x, y in inner], _NAVY_DARK)
    cv.poly([(mx(180), 160), (mx(214), 160), (mx(214), 180)], (3, 12, 28))


def _draw(cv):
    cx = 432
    left, top, right, bottom = 176, 86, 688, 166

    _tail(cv, -1)
    _tail(cv, 1)

    # Alt etiket
    cv.shadow(246, 150, 618, 204, 14)
    cv.rrect(246, 146, 618, 204, 14, _GOLD)
    cv.rrect(248.5, 146, 615.5, 201.5, 12, _NAVY_DARK)

    # Ana plaka
    cv.shadow(left, top, right, bottom, 10)
    cv.rrect(left, top, right, bottom, 10, _GOLD)
    cv.rrect(left + 4, top + 4, right - 4, bottom - 4, 7, _NAVY)
    cv.rrect(left + 8, top + 8, right - 8, bottom - 8, 4.5, (232, 196, 110), 0.75)
    cv.rrect(left + 9, top + 9, right - 9, bottom - 9, 3.8, _NAVY)
    # Ortadan yayılan hafif ışık
    m, d = cv.mask()
    d.ellipse(cv.box(cx - 170, top + 14, cx + 170, top + 46), fill=255)
    cv.fill(m.filter(ImageFilter.GaussianBlur(9 * cv.s)), (70, 130, 200), 0.28)

    # Marka yazısı
    s = cv.s
    size = 40 * s
    while True:
        f1, f2 = _font(_HEAVY, size), _font(_BOLD, size * 0.8)
        t1, t2, gap = 1.2 * s, 3.2 * s, 16 * s
        w1, w2 = _text_width(f1, BRAND, t1), _text_width(f2, BRAND_SUB, t2)
        total = w1 + gap + w2
        if total <= 404 * s or size < 20 * s:
            break
        size -= s
    mid = (top + bottom) / 2 + 1.5
    x0 = cv.pt(cx, 0)[0] - total / 2
    base = cv.pt(0, mid)[1] + _cap(f1) / 2
    m1 = _text_mask(cv, f1, BRAND, x0, base, t1)
    m2 = _text_mask(cv, f2, BRAND_SUB, x0 + w1 + gap, base, t2)
    for m in (m1, m2):
        sh = Image.new("L", m.size, 0)
        sh.paste(m, (0, round(2.2 * s)))
        cv.fill(sh.filter(ImageFilter.GaussianBlur(1.2 * s)), (0, 8, 22), 0.7)
    cv.fill(m1, _WHITE)
    cv.fill(m2, _GOLD_TEXT)

    half = total / s / 2
    _star(cv, cx - half - 20, mid, 8)
    _star(cv, cx + half + 20, mid, 8)

    f3 = _font(_BOLD, 19 * s)
    t3 = 1.6 * s
    w3 = _text_width(f3, TAGLINE, t3)
    base3 = cv.pt(0, 184.5)[1] + _cap(f3) / 2
    cv.fill(_text_mask(cv, f3, TAGLINE, cv.pt(cx, 0)[0] - w3 / 2, base3, t3), (255, 255, 255))


def clear_old_banner(im: Image.Image, box: tuple[int, int, int, int]) -> None:
    """Eski kurdeleyi siler; boşluğu üst ve alt zeminin geçişiyle doldurur."""
    left, top, right, bottom = box
    w = right - left

    def row(y):
        strip = im.crop((left, y, right, y + 1))
        px = strip.load()
        for x in range(w):
            px[x, 0] = tuple(max(v, f) for v, f in zip(px[x, 0], (242, 250, 252)))
        return strip.resize((12, 1), Image.Resampling.BOX).resize((w, 1), Image.Resampling.BICUBIC)

    pair = Image.new("RGB", (w, 2))
    pair.paste(row(top - 4), (0, 0))
    pair.paste(row(bottom + 6), (0, 1))
    im.paste(pair.resize((w, bottom - top), Image.Resampling.BILINEAR), (left, top))
    # Eski sınıf rozetinden kalan kenar kırıntısı
    im.paste((248, 252, 255), (710, 76, 724, top))


def draw_back_banner(im: Image.Image) -> None:
    sx, sy = im.size[0] / 864.0, im.size[1] / 1152.0
    cv = _Canvas(sx * _SS)
    _draw(cv)
    size = (round((_AREA[2] - _AREA[0]) * sx), round((_AREA[3] - _AREA[1]) * sy))
    layer = cv.im.resize(size, Image.Resampling.LANCZOS)
    im.paste(layer, (round(_AREA[0] * sx), round(_AREA[1] * sy)), layer)
