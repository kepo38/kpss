"""Ön kapak görseli — orijinal afiş; logo üstte, şerit altta, QR kalkar, ders sayıları yazılır."""

from __future__ import annotations

import math
from io import BytesIO
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageFont

from content.models import PrintExam

from .cover import COVER_ART_MINUTES, cover_overlay_state
from .print_dpi import (
    PRINT_DPI,
    prepare_cover_bytes_300dpi,
    save_cover_jpeg_300dpi,
    upscale_cover_canvas,
)

COVER_ART_PATH = Path(settings.BASE_DIR) / "static" / "panel" / "print-exam-cover.jpg"
BACK_ART_PATH = Path(settings.BASE_DIR) / "static" / "panel" / "print-exam-back.jpg"
LOGO_PATH = Path(settings.BASE_DIR) / "static" / "panel" / "zirveyol-logo.png"
_BACK_BANNER_BOX = (108, 116, 734, 242)
_BACK_BANNER_SHIFT = 36
_BACK_BASE_W = 864.0
_BACK_BASE_H = 1152.0
_BACK_TITLE_BOX = (200, 112, 666, 146)
_BACK_TITLE_TEXT_BOX = (200, 110, 666, 136)
_BACK_TITLE_NAVY = (14, 41, 71)
_BACK_COPY_BOX = (228, 948, 634, 988)
_BACK_BRAND_TITLE = "ZİRVEYOL İLKOKUL"
_BACK_COPY_LINES = (
    "Bu eserin tüm hakları ZirveYol İlkokul'a aittir.",
    "Kısmen de olsa çoğaltılamaz, izinsiz paylaşılamaz.",
)
_COVER_BASE_W = 843.0
_COVER_BASE_H = 1184.0
_LOGO_CLEAR_BOX = (320, 0, 525, 71)
_LOGO_HEIGHT = 64
_LOGO_TOP = 3
_LOGO_CENTER_X = 421

# Afişteki A harfinin kutusu ve punto merkezi (843×1184 tabanında; yüksek çözünürlükte ölçeklenir).
_LETTER_BOX = (40, 62, 108, 122)
_LETTER_CENTER = (72, 92)
_STATS_PILL = (306, 828, 536, 859)
_STATS_FILL = (14, 41, 69)
_SUBJECT_CLEAR_BOX = (184, 864, 658, 916)
_SUBJECT_CENTER_X = 421
_SUBJECT_LINE_YS = (876, 903)
_SUBJECT_TEXT = (28, 32, 38)
_COVER_SUBJECTS: tuple[tuple[str, str], ...] = (
    ("ilk-turkce", "Türkçe"),
    ("ilk-matematik", "Matematik"),
    ("ilk-fen", "Fen Bilimleri"),
    ("ilk-sosyal", "Sosyal Bilgiler"),
    ("ilk-din", "Din Kültürü ve Ahlak Bilgisi"),
    ("ilk-ingilizce", "İngilizce"),
)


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


def _scale(im: Image.Image) -> tuple[float, float]:
    return im.size[0] / _COVER_BASE_W, im.size[1] / _COVER_BASE_H


def _scaled_box(im: Image.Image, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    sx, sy = _scale(im)
    return (
        int(round(box[0] * sx)),
        int(round(box[1] * sy)),
        int(round(box[2] * sx)),
        int(round(box[3] * sy)),
    )


def _gold_start(px, y: int, width: int, sx: float) -> int:
    start = int(round(80 * sx))
    end = min(width, int(round(200 * sx)))
    for x in range(start, end):
        if _is_gold(px[x, y]):
            return x
    return int(round(136 * sx))


def _erase_letter(im: Image.Image) -> None:
    sx, _sy = _scale(im)
    src = im.copy()
    px = im.load()
    srcpx = src.load()
    left, top, right, bottom = _scaled_box(im, _LETTER_BOX)
    min_x = max(4, int(round(4 * sx)))
    max_dist = max(40, int(round(80 * sx)))
    margin = max(2, int(round(3 * sx)))
    for y in range(top, bottom):
        gold = _gold_start(srcpx, y, im.size[0], sx)
        limit = min(gold - margin, right)
        for x in range(left, limit):
            fill = None
            for dist in range(1, max_dist):
                for nx in (left - dist, limit + dist):
                    if min_x <= nx < gold - 1 and not _is_gold(srcpx[nx, y]):
                        r, g, b = srcpx[nx, y]
                        if r < 75 and b > r and (r + g + b) / 3 < 105:
                            fill = (r, g, b)
                            break
                if fill:
                    break
            if fill:
                px[x, y] = fill


def _draw_letter(im: Image.Image, letter: str) -> None:
    sx, sy = _scale(im)
    draw = ImageDraw.Draw(im)
    max_h = int(round(54 * sy))
    max_w = int(round(58 * sx))
    hi = int(round(74 * sy))
    lo = max(20, int(round(36 * sy)))
    chosen = None
    for size in range(hi, lo, -1):
        font = _font(("ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"), size)
        box = draw.textbbox((0, 0), letter, font=font)
        width, height = box[2] - box[0], box[3] - box[1]
        if height <= max_h and width <= max_w:
            chosen = (font, box, width, height)
            break
    if chosen is None:
        font = _font(("ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"), max(24, int(round(48 * sy))))
        box = draw.textbbox((0, 0), letter, font=font)
        chosen = (font, box, box[2] - box[0], box[3] - box[1])
    font, box, width, height = chosen
    cx, cy = _LETTER_CENTER[0] * sx, _LETTER_CENTER[1] * sy
    x = cx - width / 2 - box[0]
    y = cy - height / 2 - box[1]
    draw.text((x, y), letter, font=font, fill=(255, 255, 255))


def _draw_stats(im: Image.Image, questions: int, minutes: int) -> None:
    sx, sy = _scale(im)
    pill = _scaled_box(im, _STATS_PILL)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle(pill, radius=max(6, int(round(10 * sy))), fill=_STATS_FILL)
    text = f"{questions} SORU - {minutes} DAKİKA"
    max_w = int(round(206 * sx))
    max_h = int(round(20 * sy))
    hi = int(round(21 * sy))
    lo = max(10, int(round(11 * sy)))
    chosen = None
    for size in range(hi, lo, -1):
        font = _font(("arialbd.ttf", "DejaVuSans-Bold.ttf"), size)
        box = draw.textbbox((0, 0), text, font=font)
        width, height = box[2] - box[0], box[3] - box[1]
        if width <= max_w and height <= max_h:
            chosen = (font, box, width, height)
            break
    if chosen is None:
        font = _font(("arialbd.ttf", "DejaVuSans-Bold.ttf"), max(10, int(round(12 * sy))))
        box = draw.textbbox((0, 0), text, font=font)
        chosen = (font, box, box[2] - box[0], box[3] - box[1])
    font, box, width, height = chosen
    left, top, right, bottom = pill
    x = (left + right) / 2 - width / 2 - box[0]
    y = (top + bottom) / 2 - height / 2 - box[1]
    draw.text((x, y), text, font=font, fill=(255, 255, 255))


def cover_subject_counts(exam: PrintExam | None) -> list[tuple[str, int]]:
    """Kapaktaki ders sırası ve o denemedeki soru adedi."""
    from .assemble import included_subjects_for_exam, subject_order_for_exam

    names = {slug: name for slug, name in _COVER_SUBJECTS}
    counts = {slug: 0 for slug, _name in _COVER_SUBJECTS}
    if exam is not None and getattr(exam, "pk", None):
        from content.models import PrintExamItem

        slugs = PrintExamItem.objects.filter(exam_id=exam.pk).values_list(
            "question__topic__subject__slug", flat=True
        )
        for slug in slugs:
            if slug in counts:
                counts[slug] += 1
    order = subject_order_for_exam(exam)
    included = set(included_subjects_for_exam(exam))
    return [
        (names[slug], counts[slug])
        for slug in order
        if slug in names and slug in included
    ]


def subject_count_lines(exam: PrintExam | None) -> tuple[str, str]:
    rows = cover_subject_counts(exam)
    first = " · ".join(f"{name} ({n})" for name, n in rows[:4])
    second = " · ".join(f"{name} ({n})" for name, n in rows[4:])
    return first, second


def _row_fill(px, y: int, left: int, right: int) -> tuple[int, int, int]:
    samples = [px[x, y] for x in range(left, left + 8)]
    samples += [px[x, y] for x in range(right - 8, right)]
    r = sum(p[0] for p in samples) // len(samples)
    g = sum(p[1] for p in samples) // len(samples)
    b = sum(p[2] for p in samples) // len(samples)
    return (r, g, b)


def _clear_subject_text(im: Image.Image) -> None:
    px = im.load()
    left, top, right, bottom = _scaled_box(im, _SUBJECT_CLEAR_BOX)
    ref_y = max(0, top - 1)
    ref_bot = min(im.size[1] - 1, bottom)
    samples = [px[x, ref_y] for x in range(left, left + 24)]
    samples += [px[x, ref_bot] for x in range(right - 24, right)]
    fill = (
        sum(p[0] for p in samples) // len(samples),
        sum(p[1] for p in samples) // len(samples),
        sum(p[2] for p in samples) // len(samples),
    )
    for y in range(top, bottom):
        for x in range(left, right):
            px[x, y] = fill


def _draw_subject_counts(im: Image.Image, exam: PrintExam | None) -> None:
    sx, sy = _scale(im)
    _clear_subject_text(im)
    draw = ImageDraw.Draw(im)
    lines = subject_count_lines(exam)
    max_w = int(round(458 * sx))
    max_h = int(round(17 * sy))
    hi = int(round(16 * sy))
    lo = max(9, int(round(11 * sy)))
    chosen = None
    for size in range(hi, lo, -1):
        face = _font(("arialbd.ttf", "DejaVuSans-Bold.ttf"), size)
        widths = []
        heights = []
        for line in lines:
            box = draw.textbbox((0, 0), line, font=face)
            widths.append(box[2] - box[0])
            heights.append(box[3] - box[1])
        if max(widths) <= max_w and max(heights) <= max_h:
            chosen = face
            break
    face = chosen or _font(("arialbd.ttf", "DejaVuSans-Bold.ttf"), max(9, int(round(12 * sy))))
    center_x = _SUBJECT_CENTER_X * sx
    for line, base_cy in zip(lines, _SUBJECT_LINE_YS):
        box = draw.textbbox((0, 0), line, font=face)
        width = box[2] - box[0]
        height = box[3] - box[1]
        x = center_x - width / 2 - box[0]
        y = base_cy * sy - height / 2 - box[1]
        draw.text((x, y), line, font=face, fill=_SUBJECT_TEXT)


def _logo_image() -> Image.Image:
    """Beyaz zemini silinmiş ZirveYol İlkokul logosu."""
    with Image.open(LOGO_PATH) as source:
        logo = source.convert("RGBA")
    px = logo.load()
    width, height = logo.size
    for y in range(height):
        for x in range(width):
            r, g, b, _a = px[x, y]
            light = min(r, g, b)
            if light >= 248:
                px[x, y] = (r, g, b, 0)
            elif light >= 228:
                px[x, y] = (r, g, b, int(255 * (248 - light) / 20))
    box = logo.getbbox()
    return logo.crop(box) if box else logo


def _stamp_front_logo(im: Image.Image) -> None:
    """Üst ortadaki afiş logosunu temizleyip net ZirveYol İlkokul logosunu basar."""
    sx, sy = _scale(im)
    left, top, right, bottom = _scaled_box(im, _LOGO_CLEAR_BOX)
    im.paste(Image.new("RGB", (right - left, bottom - top), (255, 255, 255)), (left, top))
    logo = _logo_image()
    target_h = max(1, int(round(_LOGO_HEIGHT * sy)))
    width = max(1, int(round(target_h * logo.size[0] / logo.size[1])))
    placed = logo.resize((width, target_h), Image.Resampling.LANCZOS)
    x = int(round(_LOGO_CENTER_X * sx)) - width // 2
    y = int(round(_LOGO_TOP * sy))
    im.paste(placed, (x, y), placed)


def _custom_cover_bytes(exam: PrintExam | None) -> tuple[bytes, str] | None:
    image = getattr(exam, "front_cover_image", None) if exam is not None else None
    if not image:
        return None
    name = (getattr(image, "name", "") or "").lower()
    content_type = "image/png" if name.endswith(".png") else "image/jpeg"
    if name.endswith(".webp"):
        content_type = "image/webp"
    image.open("rb")
    try:
        payload = image.read()
    finally:
        image.close()
    if not payload:
        return None
    try:
        with Image.open(BytesIO(payload)) as check:
            dpi = check.info.get("dpi")
            dpi_ok = bool(
                isinstance(dpi, tuple)
                and len(dpi) >= 2
                and abs(float(dpi[0]) - PRINT_DPI) < 1.0
                and abs(float(dpi[1]) - PRINT_DPI) < 1.0
            )
            if dpi_ok:
                return payload, content_type
        return prepare_cover_bytes_300dpi(payload, filename=name or "cover.jpg")
    except Exception:
        return payload, content_type


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _back_corner_fill(x: int, y: int) -> tuple[int, int, int]:
    """4. sınıf rozetinin arkasındaki köşe süslerini sürdürür."""
    color = (248, 252, 255)
    shapes = (
        ((730.5, 15.74), 29.4, (242, 177, 15)),
        ((951.59, -79.07), 211.92, (0, 185, 226)),
        ((866.59, -0.61), 61.05, (13, 42, 72)),
        ((874.29, 141.16), 40.2, (242, 176, 18)),
    )
    for (cx, cy), radius, fill in shapes:
        dist = math.hypot(x - cx, y - cy)
        if dist <= radius - 0.7:
            color = fill
        elif dist < radius + 0.7:
            color = _blend(color, fill, (radius + 0.7 - dist) / 1.4)
    return color


def _erase_back_grade_badge(im: Image.Image) -> None:
    """Sağ üstteki 4. sınıf rozetini ve kurdelelerini siler; köşe daireleri kalır."""
    px = im.load()
    cx, cy, radius = 779.0, 100.5, 66.5
    for y in range(32, 190):
        for x in range(722, 848):
            dist = math.hypot(x - cx, y - cy)
            ribbon = 136 <= y <= 180 and 733 <= x <= 828
            if dist <= radius or ribbon:
                px[x, y] = _back_corner_fill(x, y)


def _back_grade_label(exam: PrintExam | None) -> str:
    grade = getattr(exam, "grade", None) or 4
    try:
        grade = int(grade)
    except (TypeError, ValueError):
        grade = 4
    if grade not in {1, 2, 3, 4}:
        grade = 4
    return f"{grade}. SINIF"


def _draw_back_grade(im: Image.Image, exam: PrintExam | None) -> None:
    """Sayfanın en üst ortasına denemenin sınıfını basar (300 DPI ölçekli)."""
    label = _back_grade_label(exam)
    sx = im.size[0] / 864.0
    sy = im.size[1] / 1152.0
    s = (sx + sy) / 2.0
    draw = ImageDraw.Draw(im)
    font = _font(("ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"), max(16, int(round(22 * s))))
    tracking = max(1, int(round(3 * sx)))
    glyphs = []
    text_w = 0
    top_ink = 0
    bottom_ink = 0
    for index, char in enumerate(label):
        box = draw.textbbox((0, 0), char, font=font)
        glyphs.append((char, box))
        text_w += box[2] - box[0]
        if index:
            text_w += tracking
        top_ink = min(top_ink, box[1]) if index else box[1]
        bottom_ink = max(bottom_ink, box[3])
    text_h = bottom_ink - top_ink
    pad_x, pad_y = int(round(18 * sx)), int(round(8 * sy))
    box_w = text_w + pad_x * 2
    box_h = text_h + pad_y * 2
    cx = im.size[0] / 2.0
    left = int(round(cx - box_w / 2.0))
    top = int(round(10 * sy))
    right = left + int(box_w)
    bottom = top + int(box_h)
    outer_w = max(1, int(round(2 * s)))
    inner_w = max(1, int(round(1 * s)))
    inset = max(2, int(round(3 * s)))
    draw.rounded_rectangle(
        (left, top, right, bottom),
        radius=max(3, int(round(5 * s))),
        fill=(251, 247, 238),
        outline=(196, 163, 90),
        width=outer_w,
    )
    draw.rounded_rectangle(
        (left + inset, top + inset, right - inset, bottom - inset),
        radius=max(2, int(round(3 * s))),
        outline=(196, 163, 90),
        width=inner_w,
    )
    x = cx - text_w / 2.0
    y = top + pad_y - top_ink
    for index, (char, box) in enumerate(glyphs):
        draw.text((x - box[0], y), char, font=font, fill=(44, 36, 104))
        x += (box[2] - box[0]) + tracking
    rule_y = (top + bottom) // 2
    rule_far = int(round(78 * sx))
    rule_near = int(round(12 * sx))
    draw.line((left - rule_far, rule_y, left - rule_near, rule_y), fill=(196, 163, 90), width=outer_w)
    draw.line((right + rule_near, rule_y, right + rule_far, rule_y), fill=(196, 163, 90), width=outer_w)


def _back_scale(im: Image.Image) -> tuple[float, float]:
    return im.size[0] / _BACK_BASE_W, im.size[1] / _BACK_BASE_H


def _back_scaled_box(im: Image.Image, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    sx, sy = _back_scale(im)
    return (
        int(round(box[0] * sx)),
        int(round(box[1] * sy)),
        int(round(box[2] * sx)),
        int(round(box[3] * sy)),
    )


def _fit_centered_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    box: tuple[int, int, int, int],
    fill: tuple[int, int, int],
    names: tuple[str, ...],
    hi: int,
    lo: int,
) -> None:
    left, top, right, bottom = box
    max_w = max(1, right - left - 8)
    max_h = max(1, bottom - top - 4)
    chosen = None
    for size in range(hi, lo, -1):
        font = _font(names, size)
        ink = draw.textbbox((0, 0), text, font=font)
        width, height = ink[2] - ink[0], ink[3] - ink[1]
        if width <= max_w and height <= max_h:
            chosen = (font, ink, width, height)
            break
    if chosen is None:
        font = _font(names, max(lo, 10))
        ink = draw.textbbox((0, 0), text, font=font)
        chosen = (font, ink, ink[2] - ink[0], ink[3] - ink[1])
    font, ink, width, height = chosen
    x = (left + right) / 2 - width / 2 - ink[0]
    y = (top + bottom) / 2 - height / 2 - ink[1]
    draw.text((x, y), text, font=font, fill=fill)


def _relabel_back_brand(im: Image.Image) -> None:
    """Arka kapak şeridi ve telif satırındaki kurum adını ZirveYol yapar."""
    sy = _back_scale(im)[1]
    draw = ImageDraw.Draw(im)
    title = _back_scaled_box(im, _BACK_TITLE_BOX)
    draw.rectangle(title, fill=_BACK_TITLE_NAVY)
    _fit_centered_text(
        draw,
        _BACK_BRAND_TITLE,
        _back_scaled_box(im, _BACK_TITLE_TEXT_BOX),
        (255, 255, 255),
        ("ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"),
        max(20, int(round(30 * sy))),
        max(14, int(round(18 * sy))),
    )
    copy_box = _back_scaled_box(im, _BACK_COPY_BOX)
    draw.rectangle(copy_box, fill=(255, 255, 255))
    mid = (copy_box[1] + copy_box[3]) // 2
    line_h = max(12, int(round(16 * sy)))
    _fit_centered_text(
        draw,
        _BACK_COPY_LINES[0],
        (copy_box[0], copy_box[1], copy_box[2], mid),
        (32, 36, 40),
        ("arial.ttf", "DejaVuSans.ttf"),
        line_h,
        max(9, int(round(11 * sy))),
    )
    _fit_centered_text(
        draw,
        _BACK_COPY_LINES[1],
        (copy_box[0], mid, copy_box[2], copy_box[3]),
        (32, 36, 40),
        ("arial.ttf", "DejaVuSans.ttf"),
        line_h,
        max(9, int(round(11 * sy))),
    )


def render_back_image(exam: PrintExam | None = None) -> tuple[bytes, str]:
    """Arka kapakta yuvarlak logolar kalkar, şerit yukarı alınır, sınıf üst ortaya 300 DPI basılır."""
    src = Image.open(BACK_ART_PATH).convert("RGB")
    im = src.copy()
    px = im.load()
    sp = src.load()
    for y in range(32, 146):
        for x in range(350, 518):
            r, g, b = sp[x, y]
            if r > 250 and g > 250 and b > 248:
                continue
            if y < 128:
                px[x, y] = (255, 255, 255)
            else:
                px[x, y] = sp[300, y]
    left, top, right, bottom = _BACK_BANNER_BOX
    banner = im.crop(_BACK_BANNER_BOX)
    im.paste(Image.new("RGB", (right - left, bottom - top), (255, 255, 255)), (left, top))
    im.paste(banner, (left, top - _BACK_BANNER_SHIFT))
    op = src.load()
    dp = im.load()
    for y in range(0, 250):
        for x in list(range(0, left)) + list(range(right, im.size[0])):
            dp[x, y] = op[x, y]
    _erase_back_grade_badge(im)
    src.close()
    im = upscale_cover_canvas(im)
    _relabel_back_brand(im)
    _draw_back_grade(im, exam)
    return save_cover_jpeg_300dpi(im), "image/jpeg"


def render_cover_image(exam: PrintExam | None, booklet_kind: str) -> tuple[bytes, str]:
    """Kurs kapağı varsa o basılır; yoksa orijinal afiş 300 DPI A4, QR'sız ve ders sayılı."""
    custom = _custom_cover_bytes(exam)
    if custom is not None:
        return custom
    original = COVER_ART_PATH.read_bytes()
    state = cover_overlay_state(exam, booklet_kind)
    im = Image.open(BytesIO(original)).convert("RGB")
    if state["show_kind"]:
        _erase_letter(im)
    im = upscale_cover_canvas(im)
    if state["show_kind"]:
        _draw_letter(im, str(state["kind"]))
    if state["show_stats"]:
        questions = 0
        minutes = COVER_ART_MINUTES
        if exam is not None:
            questions = int(exam.question_count or 0)
            minutes = int(getattr(exam, "duration_minutes", None) or COVER_ART_MINUTES)
        _draw_stats(im, questions, minutes)
    _draw_subject_counts(im, exam)
    _stamp_front_logo(im)
    return save_cover_jpeg_300dpi(im), "image/jpeg"
