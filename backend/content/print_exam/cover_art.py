"""Ön kapak görseli — orijinal afiş; yalnızca harf, soru sayısı ve süre değişir."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

from content.models import PrintExam

from .cover import COVER_ART_MINUTES, cover_overlay_state

COVER_ART_PATH = Path(settings.BASE_DIR) / "static" / "panel" / "print-exam-cover.jpg"

# Afişteki A harfinin kutusu ve punto merkezi.
_LETTER_BOX = (42, 57, 112, 115)
_LETTER_CENTER = (74, 87)
_STATS_PILL = (313, 805, 549, 835)
_STATS_FILL = (15, 38, 68)


def _font(names: tuple[str, ...], size: int) -> ImageFont.ImageFont:
    roots = (Path(r"C:\Windows\Fonts"), Path("/usr/share/fonts/truetype/dejavu"))
    for root in roots:
        for name in names:
            path = root / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _is_gold(pixel: tuple[int, int, int]) -> bool:
    r, g, b = pixel
    return r > 145 and g > 95 and b < 170 and r > b + 25


def _gold_start(px, y: int) -> int:
    for x in range(80, 200):
        if _is_gold(px[x, y]):
            return x
    return 140


def _erase_letter(im: Image.Image) -> None:
    src = im.copy()
    px = im.load()
    srcpx = src.load()
    left, top, right, bottom = _LETTER_BOX
    for y in range(top, bottom):
        gold = _gold_start(srcpx, y)
        limit = min(gold - 3, right)
        for x in range(left, limit):
            fill = None
            for dist in range(1, 80):
                for nx in (left - dist, limit + dist):
                    if 4 <= nx < gold - 1 and not _is_gold(srcpx[nx, y]):
                        r, g, b = srcpx[nx, y]
                        if r < 75 and b > r and (r + g + b) / 3 < 105:
                            fill = (r, g, b)
                            break
                if fill:
                    break
            if fill:
                px[x, y] = fill


def _draw_letter(im: Image.Image, letter: str) -> None:
    draw = ImageDraw.Draw(im)
    chosen = None
    for size in range(72, 36, -1):
        font = _font(("ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"), size)
        box = draw.textbbox((0, 0), letter, font=font)
        width, height = box[2] - box[0], box[3] - box[1]
        if height <= 52 and width <= 58:
            chosen = (font, box, width, height)
            break
    if chosen is None:
        font = _font(("ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"), 48)
        box = draw.textbbox((0, 0), letter, font=font)
        chosen = (font, box, box[2] - box[0], box[3] - box[1])
    font, box, width, height = chosen
    cx, cy = _LETTER_CENTER
    x = cx - width / 2 - box[0]
    y = cy - height / 2 - box[1]
    draw.text((x, y), letter, font=font, fill=(255, 255, 255))


def _draw_stats(im: Image.Image, questions: int, minutes: int) -> None:
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle(_STATS_PILL, radius=15, fill=_STATS_FILL)
    text = f"{questions} SORU - {minutes} DAKİKA"
    chosen = None
    for size in range(20, 11, -1):
        font = _font(("arialbd.ttf", "DejaVuSans-Bold.ttf"), size)
        box = draw.textbbox((0, 0), text, font=font)
        width, height = box[2] - box[0], box[3] - box[1]
        if width <= 210 and height <= 20:
            chosen = (font, box, width, height)
            break
    if chosen is None:
        font = _font(("arialbd.ttf", "DejaVuSans-Bold.ttf"), 12)
        box = draw.textbbox((0, 0), text, font=font)
        chosen = (font, box, box[2] - box[0], box[3] - box[1])
    font, box, width, height = chosen
    left, top, right, bottom = _STATS_PILL
    x = (left + right) / 2 - width / 2 - box[0]
    y = (top + bottom) / 2 - height / 2 - box[1]
    draw.text((x, y), text, font=font, fill=(255, 255, 255))


def render_cover_image(exam: PrintExam | None, booklet_kind: str) -> tuple[bytes, str]:
    """Afiş değerleri aynıysa orijinal dosya; değilse yalnızca değişen alanlar."""
    original = COVER_ART_PATH.read_bytes()
    state = cover_overlay_state(exam, booklet_kind)
    if not state["show_kind"] and not state["show_stats"]:
        return original, "image/jpeg"
    im = Image.open(BytesIO(original)).convert("RGB")
    if state["show_kind"]:
        _erase_letter(im)
        _draw_letter(im, str(state["kind"]))
    if state["show_stats"]:
        questions = 0
        minutes = COVER_ART_MINUTES
        if exam is not None:
            questions = int(exam.question_count or 0)
            minutes = int(getattr(exam, "duration_minutes", None) or COVER_ART_MINUTES)
        _draw_stats(im, questions, minutes)
    out = BytesIO()
    im.save(out, format="JPEG", quality=94, subsampling=0)
    return out.getvalue(), "image/jpeg"
