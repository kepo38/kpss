"""Uzun PDF’yi Gemini’nin tek yanıtta bitireceği sayfa gruplarına böler."""

from __future__ import annotations

PAGES_PER_CHUNK = 5


def _fitz():
    try:
        import fitz
    except ImportError:
        return None
    return fitz


def pdf_page_count(data: bytes) -> int:
    fitz = _fitz()
    if not fitz or not data:
        return 0
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        return 0
    try:
        return int(doc.page_count)
    finally:
        doc.close()


def pdf_page_texts(data: bytes) -> list[str]:
    fitz = _fitz()
    if not fitz or not data:
        return []
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        return []
    try:
        return [(page.get_text() or "") for page in doc]
    finally:
        doc.close()


def pdf_read_chunks(data: bytes, filename: str = "") -> list[tuple[str, bytes, int]]:
    """(mime, bayt, ilk sayfa indeksi). Kısa PDF ve görsel tek parça kalır."""
    name = (filename or "").lower()
    if not (data or b"").lstrip().startswith(b"%PDF") and not name.endswith(".pdf"):
        return []
    fitz = _fitz()
    if not fitz:
        return [("application/pdf", data, 0)]
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        return [("application/pdf", data, 0)]
    try:
        total = int(doc.page_count)
        if total <= PAGES_PER_CHUNK:
            return [("application/pdf", data, 0)]
        chunks: list[tuple[str, bytes, int]] = []
        for start in range(0, total, PAGES_PER_CHUNK):
            part = fitz.open()
            part.insert_pdf(doc, from_page=start, to_page=min(total, start + PAGES_PER_CHUNK) - 1)
            chunks.append(("application/pdf", part.tobytes(), start))
            part.close()
        return chunks
    finally:
        doc.close()


def render_page_png(data: bytes, page_index: int, scale: float = 2.0) -> bytes:
    fitz = _fitz()
    if not fitz:
        return b""
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        if page_index < 0 or page_index >= doc.page_count:
            return b""
        pix = doc[page_index].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()


def crop_page_png(
    data: bytes,
    page_index: int,
    box: list[float],
    scale: float = 2.0,
    pad: float = 0.012,
) -> bytes:
    """box 0–1 veya 0–1000 olabilir: [x, y, w, h] ya da [ymin, xmin, ymax, xmax]."""
    fitz = _fitz()
    if not fitz or len(box) < 4:
        return b""
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        if page_index < 0 or page_index >= doc.page_count:
            return b""
        page = doc[page_index]
        rect = page.rect
        nums = [float(v) for v in box[:4]]
        if max(nums) > 1.5:
            nums = [v / 1000.0 for v in nums]
        x, y, w, h = nums
        # Gemini bazen [ymin, xmin, ymax, xmax] verir.
        if w > 1 or h > 1 or x + w > 1.05 or y + h > 1.05:
            ymin, xmin, ymax, xmax = nums
            x, y, w, h = xmin, ymin, max(0.01, xmax - xmin), max(0.01, ymax - ymin)
        x0 = max(0.0, x - pad) * rect.width
        y0 = max(0.0, y - pad) * rect.height
        x1 = min(1.0, x + w + pad) * rect.width
        y1 = min(1.0, y + h + pad) * rect.height
        if x1 - x0 < 8 or y1 - y0 < 8:
            return b""
        clip = fitz.Rect(x0, y0, x1, y1)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False)
        return pix.tobytes("png")
    finally:
        doc.close()
