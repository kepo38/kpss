"""Matbaa 300 DPI görsel hazırlama — kapak, soru, çözüm ve serbest görseller."""

from __future__ import annotations

import os
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageFilter, ImageOps

PRINT_DPI = 300
A4_W_300DPI = 2480  # 210 mm @ 300 DPI
A4_H_300DPI = 3508  # 297 mm @ 300 DPI
QUESTION_MIN_LONG_EDGE_PX = 1050  # ~89 mm sütun genişliği @ 300 DPI
QUESTION_MAX_LONG_EDGE_PX = 2480  # A4 genişliği @ 300 DPI
MAX_UPSCALE_RATIO = 2.5


def _is_svg(filename: str = "", content_type: str = "") -> bool:
    name = (filename or "").lower()
    ctype = (content_type or "").split(";")[0].strip().lower()
    return name.endswith(".svg") or ctype == "image/svg+xml"


def _has_alpha(im: Image.Image) -> bool:
    if im.mode in ("RGBA", "LA"):
        return True
    if im.mode == "P" and "transparency" in im.info:
        return True
    return False


def upscale_cover_canvas(
    im: Image.Image,
    target_size: tuple[int, int] = (A4_W_300DPI, A4_H_300DPI),
) -> Image.Image:
    """Kapak şablonunu A4 300 DPI (2480×3508) tuvaline LANCZOS ile yükseltir."""
    rgb = im.convert("RGB")
    if rgb.size == target_size:
        return rgb
    upscaled = rgb.size[0] < target_size[0] or rgb.size[1] < target_size[1]
    out = rgb.resize(target_size, Image.Resampling.LANCZOS)
    if upscaled:
        out = out.filter(ImageFilter.UnsharpMask(radius=1.1, percent=110, threshold=3))
    return out


def save_cover_jpeg_300dpi(im: Image.Image, *, quality: int = 95) -> bytes:
    buf = BytesIO()
    im.convert("RGB").save(
        buf,
        format="JPEG",
        quality=quality,
        subsampling=0,
        optimize=True,
        dpi=(PRINT_DPI, PRINT_DPI),
    )
    return buf.getvalue()


def _read_bytes(raw_or_upload) -> tuple[bytes, str, str]:
    if isinstance(raw_or_upload, (bytes, bytearray)):
        return bytes(raw_or_upload), "", ""
    name = getattr(raw_or_upload, "name", "") or ""
    ctype = getattr(raw_or_upload, "content_type", "") or ""
    if hasattr(raw_or_upload, "seek"):
        try:
            raw_or_upload.seek(0)
        except Exception:
            pass
    data = raw_or_upload.read()
    if hasattr(raw_or_upload, "seek"):
        try:
            raw_or_upload.seek(0)
        except Exception:
            pass
    return data, name, ctype


def _encode_300dpi_bytes(
    data: bytes,
    *,
    filename: str = "",
    min_long_edge: int,
    max_long_edge: int,
    max_upscale: float = MAX_UPSCALE_RATIO,
    force_jpeg: bool = False,
) -> tuple[bytes, str, str]:
    """Raster görseli 300 DPI metadata ve matbaa çözünürlüğü ile yeniden kodlar."""
    with Image.open(BytesIO(data)) as src:
        orig_fmt = (src.format or "").upper()
        im = ImageOps.exif_transpose(src)
        im.load()

    w, h = im.size
    long_edge = max(w, h)
    upscaled = False
    if long_edge > 0:
        if long_edge < min_long_edge:
            scale = min(min_long_edge / long_edge, max_upscale)
            if scale > 1.02:
                nw = max(1, int(round(w * scale)))
                nh = max(1, int(round(h * scale)))
                im = im.resize((nw, nh), Image.Resampling.LANCZOS)
                upscaled = True
        elif long_edge > max_long_edge:
            scale = max_long_edge / long_edge
            nw = max(1, int(round(w * scale)))
            nh = max(1, int(round(h * scale)))
            im = im.resize((nw, nh), Image.Resampling.LANCZOS)

    alpha = _has_alpha(im)
    ext = os.path.splitext(filename or "")[1].lower()
    use_png = (not force_jpeg) and (alpha or orig_fmt == "PNG" or ext == ".png")

    if upscaled:
        if alpha:
            rgb_part = im.convert("RGB").filter(
                ImageFilter.UnsharpMask(radius=1.0, percent=100, threshold=4)
            )
            a_band = im.convert("RGBA").getchannel("A")
            im = rgb_part.convert("RGBA")
            im.putalpha(a_band)
        else:
            im = im.convert("RGB").filter(
                ImageFilter.UnsharpMask(radius=1.0, percent=100, threshold=4)
            )

    base = os.path.splitext(os.path.basename(filename or "image"))[0] or "image"
    buf = BytesIO()
    if use_png:
        out_im = im.convert("RGBA") if alpha else im.convert("RGB")
        out_im.save(buf, format="PNG", optimize=True, dpi=(PRINT_DPI, PRINT_DPI))
        return buf.getvalue(), f"{base}.png", "image/png"

    im.convert("RGB").save(
        buf,
        format="JPEG",
        quality=95,
        subsampling=0,
        optimize=True,
        dpi=(PRINT_DPI, PRINT_DPI),
    )
    return buf.getvalue(), f"{base}.jpg", "image/jpeg"


def prepare_question_image_300dpi(
    upload,
    *,
    filename: str = "",
    min_px: int = QUESTION_MIN_LONG_EDGE_PX,
    max_px: int = QUESTION_MAX_LONG_EDGE_PX,
):
    """Soru, çözüm veya serbest görseli matbaa için 300 DPI ContentFile yapar."""
    if not upload:
        return upload
    data, up_name, ctype = _read_bytes(upload)
    eff_name = filename or up_name or "question.png"
    if not data or _is_svg(eff_name, ctype):
        return upload
    try:
        out_bytes, out_name, _ = _encode_300dpi_bytes(
            data,
            filename=eff_name,
            min_long_edge=min_px,
            max_long_edge=max_px,
        )
    except Exception:
        return upload
    return ContentFile(out_bytes, name=out_name)


def prepare_cover_bytes_300dpi(
    data: bytes,
    *,
    filename: str = "cover.jpg",
) -> tuple[bytes, str]:
    """Özel yüklenen kapak görselini 300 DPI A4 ölçeğinde (bytes, content_type) döndürür."""
    out_bytes, _name, ctype = _encode_300dpi_bytes(
        data,
        filename=filename,
        min_long_edge=A4_H_300DPI,
        max_long_edge=A4_H_300DPI,
        max_upscale=3.2,
    )
    return out_bytes, ctype


def prepare_cover_upload_300dpi(upload):
    """Panelden yüklenen özel ön/arka kapağı 300 DPI olarak kaydedilmeye hazırlar."""
    if not upload:
        return upload
    data, up_name, ctype = _read_bytes(upload)
    if not data or _is_svg(up_name, ctype):
        return upload
    try:
        out_bytes, out_name, _ = _encode_300dpi_bytes(
            data,
            filename=up_name or "cover.jpg",
            min_long_edge=A4_H_300DPI,
            max_long_edge=A4_H_300DPI,
            max_upscale=3.2,
        )
    except Exception:
        return upload
    return ContentFile(out_bytes, name=out_name)


def ensure_field_file_300dpi(field_file) -> bool:
    """Kayıtlı Django ImageField dosyasını gerekirse 300 DPI'ye yükseltir."""
    if not field_file or not getattr(field_file, "name", ""):
        return False
    name = field_file.name
    if _is_svg(name):
        return False
    try:
        field_file.open("rb")
        try:
            raw = field_file.read()
        finally:
            field_file.close()
        if not raw:
            return False
        with Image.open(BytesIO(raw)) as im:
            dpi = im.info.get("dpi")
            w, h = im.size
        dpi_ok = bool(
            isinstance(dpi, tuple)
            and len(dpi) >= 2
            and abs(float(dpi[0]) - PRINT_DPI) < 1.0
            and abs(float(dpi[1]) - PRINT_DPI) < 1.0
        )
        long_edge = max(w, h)
        if dpi_ok and QUESTION_MIN_LONG_EDGE_PX <= long_edge <= QUESTION_MAX_LONG_EDGE_PX:
            return False
        out_bytes, out_name, _ = _encode_300dpi_bytes(
            raw,
            filename=name,
            min_long_edge=QUESTION_MIN_LONG_EDGE_PX,
            max_long_edge=QUESTION_MAX_LONG_EDGE_PX,
        )
        old_name = name
        field_file.save(out_name, ContentFile(out_bytes), save=False)
        if old_name and field_file.name != old_name:
            try:
                field_file.storage.delete(old_name)
            except Exception:
                pass
        return True
    except Exception:
        return False


def whiten_photo_background(im: Image.Image) -> Image.Image:
    """Telefondan çekilen soru fotoğrafındaki gri/sarı kâğıt gölgesini temizler, mürekkebi netleştirir."""
    import numpy as np

    alpha = _has_alpha(im)
    a_band = im.convert("RGBA").getchannel("A") if alpha else None
    rgb = im.convert("RGB")
    w, h = rgb.size
    if w < 8 or h < 8:
        return im

    sw = max(24, min(200, w // 6))
    sh = max(24, min(200, h // 6))
    small = rgb.resize((sw, sh), Image.Resampling.BILINEAR)
    bg_small = small.filter(ImageFilter.MaxFilter(size=9)).filter(
        ImageFilter.GaussianBlur(radius=6)
    )
    bg = bg_small.resize((w, h), Image.Resampling.BILINEAR)

    arr = np.asarray(rgb, dtype=np.float32)
    bg_arr = np.maximum(np.asarray(bg, dtype=np.float32), 45.0)
    ratio = (arr / bg_arr) * 255.0
    # 18 altı koyu mürekkep siyah kalır, 238 üstü kâğıt tam beyaza (#fff) çekilir.
    stretched = np.clip((ratio - 18.0) * (255.0 / (238.0 - 18.0)), 0.0, 255.0).astype(np.uint8)
    out = Image.fromarray(stretched, mode="RGB").filter(
        ImageFilter.UnsharpMask(radius=0.8, percent=90, threshold=4)
    )
    if alpha and a_band is not None:
        rgba = out.convert("RGBA")
        rgba.putalpha(a_band)
        return rgba
    return out


def whiten_field_file_300dpi(field_file) -> bool:
    """Kayıtlı soru/çözüm görselinin zemin gölgesini temizleyip 300 DPI olarak yeniden yazar."""
    if not field_file or not getattr(field_file, "name", ""):
        return False
    name = field_file.name
    if _is_svg(name):
        return False
    field_file.open("rb")
    try:
        raw = field_file.read()
    finally:
        field_file.close()
    if not raw:
        return False
    with Image.open(BytesIO(raw)) as src:
        orig_fmt = (src.format or "").upper()
        im = ImageOps.exif_transpose(src)
        im.load()
    cleaned = whiten_photo_background(im)
    tmp = BytesIO()
    if _has_alpha(cleaned) or orig_fmt == "PNG" or name.lower().endswith(".png"):
        cleaned.save(tmp, format="PNG")
    else:
        cleaned.convert("RGB").save(tmp, format="JPEG", quality=98, subsampling=0)
    out_bytes, out_name, _ = _encode_300dpi_bytes(
        tmp.getvalue(),
        filename=name,
        min_long_edge=QUESTION_MIN_LONG_EDGE_PX,
        max_long_edge=QUESTION_MAX_LONG_EDGE_PX,
    )
    old_name = name
    field_file.save(out_name, ContentFile(out_bytes), save=False)
    if old_name and field_file.name != old_name:
        try:
            field_file.storage.delete(old_name)
        except Exception:
            pass
    return True

