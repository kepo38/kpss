"""Arka kapaktaki karekod kartı — afişteki bozuk yazının yerine 300 DPI çizilir."""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFilter

from .back_banner import _BOLD, _GOLD, _NAVY, _font, _gradient

TITLE = "KARNE VE ÇÖZÜMLER"
LINES = ("Kodu telefonla okutun,", "optik formun fotoğrafını çekin.")

# 864×1152 tabanı. Kart eski kutuyu (696, 951, 827, 1116) tamamen örter.
_CARD = (680, 949, 844, 1126)
# print-exam-back.css içindeki .pe-back-qr-live alanı (710, 962, 814, 1062) bunun içinde kalır.
_QR_PAD = (708, 960, 816, 1064)
_SS = 2
_MEDIUM = ("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")


def _fit(names, texts, size, max_w):
    size = int(size)
    while size > 8:
        font = _font(names, size)
        if max(font.getlength(t) for t in texts) <= max_w:
            return font
        size -= 1
    return _font(names, 8)


def draw_back_qr_card(im: Image.Image) -> None:
    sx, sy = im.size[0] / 864.0, im.size[1] / 1152.0
    left, top = round(_CARD[0] * sx), round(_CARD[1] * sy)
    w, h = round(_CARD[2] * sx) - left, round(_CARD[3] * sy) - top
    k = sx * _SS
    W, H = w * _SS, h * _SS

    def shape(box, r):
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).rounded_rectangle(box, radius=r, fill=255)
        return m

    outer = shape((0, 0, W - 1, H - 1), 9 * k)
    card = _gradient((W, H), _GOLD)
    b = 2.4 * k
    card.paste(_gradient((W, H), _NAVY), (0, 0), shape((b, b, W - 1 - b, H - 1 - b), 7 * k))

    pad = (
        (_QR_PAD[0] * sx - left) * _SS,
        (_QR_PAD[1] * sy - top) * _SS,
        (_QR_PAD[2] * sx - left) * _SS,
        (_QR_PAD[3] * sy - top) * _SS,
    )
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle(pad, radius=4 * k, fill=(255, 255, 255))

    max_w = W - 22 * k
    title_font = _fit(_BOLD, (TITLE,), 14.5 * k, max_w)
    body_font = _fit(_MEDIUM, LINES, 11.5 * k, max_w)
    title_h, line_h, gap = 15 * k, 14 * k, 5 * k
    block = title_h + gap + line_h * len(LINES)
    y = pad[3] + (H - b - pad[3] - block) / 2
    cx = W / 2
    draw.text((cx, y + title_h / 2), TITLE, font=title_font, fill=(248, 210, 118), anchor="mm")
    y += title_h + gap
    for line in LINES:
        draw.text((cx, y + line_h / 2), line, font=body_font, fill=(255, 255, 255), anchor="mm")
        y += line_h

    card = card.resize((w, h), Image.Resampling.LANCZOS)
    mask = outer.resize((w, h), Image.Resampling.LANCZOS)

    margin = round(10 * sx)
    shadow = Image.new("L", (w + 2 * margin, h + 2 * margin), 0)
    shadow.paste(mask.point(lambda v: int(v * 0.3)), (margin, margin))
    shadow = shadow.filter(ImageFilter.GaussianBlur(3 * sx))
    im.paste((8, 24, 48), (left - margin, top - margin + round(2.5 * sy)), shadow)
    im.paste(card, (left, top), mask)
