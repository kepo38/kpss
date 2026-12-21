"""PDF’den gömülü sayfa görselleri — ek paket yok (Pillow + ham PDF baytı)."""

from __future__ import annotations

JPEG_SOI = b"\xff\xd8\xff"
JPEG_EOI = b"\xff\xd9"
PNG_SOI = b"\x89PNG\r\n\x1a\n"
PNG_IEND = b"IEND\xaeB`\x82"
MAX_BLOBS = 12
MIN_IMAGE_BYTES = 800
MAX_INLINE_PDF = 12 * 1024 * 1024


def looks_like_pdf(data: bytes) -> bool:
    head = (data or b"")[:16].lstrip()
    return head.startswith(b"%PDF-")


def _jpegs(data: bytes) -> list[bytes]:
    out: list[bytes] = []
    i = 0
    n = len(data)
    while i < n:
        start = data.find(JPEG_SOI, i)
        if start < 0:
            break
        end = data.find(JPEG_EOI, start + 3)
        if end < 0:
            break
        chunk = data[start : end + 2]
        if len(chunk) >= MIN_IMAGE_BYTES:
            out.append(chunk)
        i = end + 2
        if len(out) >= MAX_BLOBS:
            break
    return out


def _pngs(data: bytes) -> list[bytes]:
    out: list[bytes] = []
    i = 0
    n = len(data)
    while i < n:
        start = data.find(PNG_SOI, i)
        if start < 0:
            break
        end = data.find(PNG_IEND, start + 8)
        if end < 0:
            break
        chunk = data[start : end + len(PNG_IEND)]
        if len(chunk) >= MIN_IMAGE_BYTES:
            out.append(chunk)
        i = end + 4
        if len(out) >= MAX_BLOBS:
            break
    return out


def extract_embedded_images(data: bytes) -> list[tuple[str, bytes]]:
    """PDF içindeki JPEG/PNG sayfalar. Vektör PDF’de boş döner."""
    if not data:
        return []
    blobs: list[tuple[str, bytes]] = [("image/jpeg", b) for b in _jpegs(data)]
    if len(blobs) < 2:
        blobs.extend(("image/png", b) for b in _pngs(data))
    return blobs[:MAX_BLOBS]


def gemini_blobs(data: bytes, filename: str = "") -> list[tuple[str, bytes]]:
    """Gemini’ye gidecek (mime, bayt) listesi: gömülü sayfa veya ham PDF/görsel."""
    name = (filename or "").lower()
    if looks_like_pdf(data) or name.endswith(".pdf"):
        pages = extract_embedded_images(data)
        if pages:
            return pages
        if len(data) > MAX_INLINE_PDF:
            raise ValueError(
                "PDF çok büyük ve içinde sayfa görseli yok. Daha küçük PDF veya sayfa fotoğrafı yükleyin."
            )
        return [("application/pdf", data)]
    if name.endswith(".png") or data.startswith(PNG_SOI):
        return [("image/png", data)]
    if name.endswith((".jpg", ".jpeg", ".jfif")) or data.startswith(b"\xff\xd8"):
        return [("image/jpeg", data)]
    if name.endswith(".webp"):
        return [("image/webp", data)]
    return [("image/jpeg", data)]
