"""Optik form geometrisi — 4. sınıf: iri baloncuk, ders sütunları, kalın hizalama karesi."""

from __future__ import annotations

from dataclasses import dataclass

from .constants import (
    BLEED_MM,
    MAX_QUESTIONS,
    OPTIONS,
    PAGE_H_MM,
    PAGE_W_MM,
    STUDENT_NO_DIGITS,
)
from .qr import qr_matrix

# 10×10 mm dolu siyah kare; trimden 8 mm, çevresinde ≥5 mm beyaz quiet zone.
FID_SIZE_MM = 10.0
FID_INSET_MM = 8.0
FRAME_INSET_MM = 4.5
QUIET_MM = 5.0
BUBBLE_R_MM = 2.5  # 5 mm çap
STUDENT_BUBBLE_R_MM = 1.25
HEADER_H_MM = 62.0
GRID_TOP_MM = 70.0
COL_GAP_MM = 2.6
Q_PITCH_MM = 8.4
OPT_PITCH_MM = 6.2
STUDENT_TOP_MM = 49.2
STUDENT_PITCH_MM = 3.15
QR_SIZE_MM = 25.0
MARGIN_X_MM = 26.0
CONTENT_RIGHT_MM = PAGE_W_MM - FID_INSET_MM - FID_SIZE_MM - QUIET_MM
TIMING_W_MM = 1.4
RIGHT_TIMING_X = CONTENT_RIGHT_MM - TIMING_W_MM
BUBBLE_RIGHT_MM = RIGHT_TIMING_X - 2.2
BOOKLET_MID_X_MM = 92.0
BOOKLET_BOX_TOP_MM = FID_INSET_MM + FID_SIZE_MM + QUIET_MM + 1.0 + 7.0

# 4. sınıf müfredat sırası — her ders kendi sütununda.
GRADE4_SUBJECT_ORDER = (
    "turkce",
    "turkçe",
    "matematik",
    "mat",
    "fen",
    "fen-bilimleri",
    "fen_bilimleri",
    "fenbilimleri",
    "sosyal",
    "sosyal-bilgiler",
    "sosyal_bilgiler",
    "din",
    "din-kulturu",
    "dinkulturu",
    "dkab",
    "hayat",
    "hayat-bilgisi",
    "hayat_bilgisi",
    "hayatbilgisi",
    "ingilizce",
    "english",
)


@dataclass(frozen=True)
class Fiducial:
    x: float
    y: float
    size: float = FID_SIZE_MM

    @property
    def cx(self) -> float:
        return self.x + self.size / 2

    @property
    def cy(self) -> float:
        return self.y + self.size / 2


@dataclass(frozen=True)
class BubbleLayout:
    radius: float
    opt_pitch: float
    q_pitch: float
    groups: list[tuple[str, list[int]]]
    centers: dict[int, dict[str, tuple[float, float]]]
    headers: list[tuple[str, float, float, float]]  # name, x, y, width


def fiducials() -> list[Fiducial]:
    s = FID_SIZE_MM
    i = FID_INSET_MM
    return [
        Fiducial(i, i),
        Fiducial(PAGE_W_MM - i - s, i),
        Fiducial(i, PAGE_H_MM - i - s),
        Fiducial(PAGE_W_MM - i - s, PAGE_H_MM - i - s),
    ]


def _column_metrics(n_cols: int) -> tuple[float, float, float]:
    """(yarıçap, A–D aralığı, soru aralığı) mm — hedef 5 mm çap."""
    n_cols = max(1, n_cols)
    if n_cols <= 3:
        return 2.5, 7.2, 8.8
    if n_cols == 4:
        return 2.5, 6.6, 8.6
    if n_cols == 5:
        return 2.5, 6.0, 8.4
    if n_cols == 6:
        return 2.5, 5.25, 8.4
    return 2.2, 5.35, 8.2


def _col_gap_mm(n_cols: int) -> float:
    return 2.0 if n_cols >= 6 else COL_GAP_MM


def _grid_bottom_mm() -> float:
    return PAGE_H_MM - FID_INSET_MM - FID_SIZE_MM - QUIET_MM - 8.0


def _max_rows_for_pitch(q_pitch: float) -> int:
    first_y = GRID_TOP_MM + 3.0
    last_y = _grid_bottom_mm() - 3.2
    span = last_y - first_y
    if span <= 0:
        return 1
    return max(1, int(span / max(float(q_pitch), 1.0)) + 1)


def _option_lead(col_w: float, opt_pitch: float, radius: float = BUBBLE_R_MM) -> float:
    need = (len(OPTIONS) - 1) * opt_pitch + radius + 0.8
    room = col_w - need
    floor = 4.6 if col_w < 26.0 else 6.0
    return min(8.4, max(floor, room))


def _fit_groups_to_page(
    groups: list[tuple[str, list[int]]],
) -> list[tuple[str, list[int]]]:
    """Uzun sütunu böler; 70 soru A4 optikte kesim payının üstünde kalsın."""
    cols = list(groups)
    for _ in range(10):
        n = max(1, len(cols))
        _r, _o, pitch = _column_metrics(n)
        max_rows = _max_rows_for_pitch(pitch)
        nxt: list[tuple[str, list[int]]] = []
        split = False
        for name, nums in cols:
            if len(nums) <= max_rows:
                nxt.append((name, nums))
                continue
            split = True
            for i in range(0, len(nums), max_rows):
                chunk = nums[i : i + max_rows]
                label = name
                if i and name:
                    label = f"{name} (devam)"
                nxt.append((label, chunk))
        cols = nxt
        if not split:
            break
    return cols


def _tr_upper(text: str) -> str:
    return (text or "").replace("i", "İ").replace("ı", "I").upper()


def local_numbers_by_subject(
    count: int,
    groups: list[tuple[str, list[int]]] | None,
) -> dict[int, int]:
    """Optik satır yazısı: her ders 1…n. OMR anahtarı genel soru numarası kalır."""
    count = max(0, min(int(count), MAX_QUESTIONS))
    out: dict[int, int] = {}
    if groups:
        for _name, nums in groups:
            i = 0
            for n in nums:
                if 1 <= int(n) <= count:
                    i += 1
                    out[int(n)] = i
        if out:
            return out
    return {n: n for n in range(1, count + 1)}


def normalize_groups(
    count: int,
    groups: list[tuple[str, list[int]]] | None = None,
) -> list[tuple[str, list[int]]]:
    count = max(0, min(int(count), MAX_QUESTIONS))
    if groups:
        cleaned: list[tuple[str, list[int]]] = []
        for name, nums in groups:
            keep = [n for n in nums if 1 <= n <= count]
            if keep:
                cleaned.append(((name or "").strip() or "Ders", keep))
        if cleaned:
            return cleaned
    if count == 0:
        return []
    return [("", list(range(1, count + 1)))]


def build_bubble_layout(
    count: int,
    groups: list[tuple[str, list[int]]] | None = None,
) -> BubbleLayout:
    groups = _fit_groups_to_page(normalize_groups(count, groups))
    n_cols = max(1, len(groups))
    radius, opt_pitch, q_pitch = _column_metrics(n_cols)
    usable = BUBBLE_RIGHT_MM - MARGIN_X_MM
    gap = _col_gap_mm(n_cols)
    col_w = (usable - gap * (n_cols - 1)) / n_cols
    lead = _option_lead(col_w, opt_pitch, radius)
    centers: dict[int, dict[str, tuple[float, float]]] = {}
    headers: list[tuple[str, float, float, float]] = []
    header_y = GRID_TOP_MM - 6.0
    for col, (name, nums) in enumerate(groups):
        x0 = MARGIN_X_MM + col * (col_w + gap)
        headers.append((name, x0, header_y, col_w))
        for row, n in enumerate(nums):
            y = GRID_TOP_MM + 3.0 + row * q_pitch
            opts: dict[str, tuple[float, float]] = {}
            for i, letter in enumerate(OPTIONS):
                opts[letter] = (x0 + lead + i * opt_pitch, y)
            centers[n] = opts
    return BubbleLayout(
        radius=radius,
        opt_pitch=opt_pitch,
        q_pitch=q_pitch,
        groups=groups,
        centers=centers,
        headers=headers,
    )


def question_bubble_centers(
    count: int,
    groups: list[tuple[str, list[int]]] | None = None,
) -> dict[int, dict[str, tuple[float, float]]]:
    """Soru no → {A..D: (x_mm, y_mm)} daire merkezleri."""
    return build_bubble_layout(count, groups).centers


def booklet_kind_centers() -> dict[str, tuple[float, float]]:
    """Optik formdaki A/B kitapçık baloncuk merkezleri."""
    cy = BOOKLET_BOX_TOP_MM + 10.4
    return {
        "A": (BOOKLET_MID_X_MM + 16.0, cy),
        "B": (BOOKLET_MID_X_MM + 34.0, cy),
    }


def student_no_centers() -> dict[int, dict[int, tuple[float, float]]]:
    """Basamak (0=solda) → {rakam: (x, y)} — üst bant, yatay 0–9 (ders sütununa binmez)."""
    out: dict[int, dict[int, tuple[float, float]]] = {}
    x0 = 32.0
    for d in range(STUDENT_NO_DIGITS):
        row: dict[int, tuple[float, float]] = {}
        for digit in range(10):
            row[digit] = (
                x0 + digit * 3.7,
                STUDENT_TOP_MM + d * STUDENT_PITCH_MM,
            )
        out[d] = row
    return out


def subject_sort_key(slug: str, name: str) -> tuple[int, str]:
    key = (slug or "").strip().lower().replace(" ", "")
    if key.startswith("ilk3-"):
        key = key[5:]
    elif key.startswith("ilk-"):
        key = key[4:]
    aliases = {s.replace("-", "").replace("_", ""): i for i, s in enumerate(GRADE4_SUBJECT_ORDER)}
    compact = key.replace("-", "").replace("_", "")
    if compact in aliases:
        return (aliases[compact], name)
    return (100 + len(name), name.lower())


def _qr_block(url: str, x: float, y: float, size_mm: float) -> str:
    """QR modüllerini ana SVG mm koordinatına çizer; iç içe svg ölçeği kullanılmaz."""
    matrix = qr_matrix(url)
    n = len(matrix)
    quiet = 4
    dim = n + quiet * 2
    module = size_mm / dim
    parts = [
        f'<rect x="{x}" y="{y}" width="{size_mm}" height="{size_mm}" fill="#fff"/>'
    ]
    for row_i, row in enumerate(matrix):
        for col_i, bit in enumerate(row):
            if not bit:
                continue
            parts.append(
                f'<rect x="{x + (col_i + quiet) * module:.3f}" '
                f'y="{y + (row_i + quiet) * module:.3f}" '
                f'width="{module:.3f}" height="{module:.3f}" fill="#000000"/>'
            )
    return "".join(parts)


def crop_marks_svg() -> str:
    """Taşma payı içindeki kesim işaretleri (trim kutusu köşeleri)."""
    b = BLEED_MM
    w, h = PAGE_W_MM, PAGE_H_MM
    marks = []
    segs = [
        (b - 3, b, b, b),
        (b, b - 3, b, b),
        (b + w, b, b + w + 3, b),
        (b + w, b - 3, b + w, b),
        (b - 3, b + h, b, b + h),
        (b, b + h, b, b + h + 3),
        (b + w, b + h, b + w + 3, b + h),
        (b + w, b + h, b + w, b + h + 3),
    ]
    for x1, y1, x2, y2 in segs:
        marks.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            'stroke="#000" stroke-width="0.2" />'
        )
    return "".join(marks)


INK = "#C2185B"
INK_DARK = "#AD1457"
LETTER = "#E91E63"
ZEBRA = "#F8E6EE"


def optical_form_svg(
    *,
    question_count: int,
    qr_url: str,
    title: str,
    school: str = "",
    grade_label: str = "",
    exam_date: str = "",
    filled: dict[int, str] | None = None,
    student_no: str = "",
    groups: list[tuple[str, list[int]]] | None = None,
    logo_href: str = "",
    booklet_kind: str = "",
) -> str:
    """A4 4. sınıf optik form — 10 mm fiducial, 5 mm baloncuk, OMR ile aynı merkezler."""
    filled = filled or {}
    layout = build_bubble_layout(question_count, groups)
    fids = fiducials()
    frame_x = FRAME_INSET_MM
    frame_y = FRAME_INSET_MM
    frame_w = PAGE_W_MM - 2 * FRAME_INSET_MM
    frame_h = PAGE_H_MM - 2 * FRAME_INSET_MM
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PAGE_W_MM} {PAGE_H_MM}" '
        f'width="{PAGE_W_MM}mm" height="{PAGE_H_MM}mm">'
        f'<rect width="{PAGE_W_MM}" height="{PAGE_H_MM}" fill="#fff"/>'
        f'<rect x="{frame_x}" y="{frame_y}" width="{frame_w}" height="{frame_h}" '
        f'fill="none" stroke="{INK}" stroke-width="0.55"/>'
    ]
    for fid in fids:
        parts.append(
            f'<rect x="{fid.x - 1.2}" y="{fid.y - 1.2}" width="{fid.size + 2.4}" '
            f'height="{fid.size + 2.4}" fill="#ffffff"/>'
        )
        parts.append(
            f'<rect x="{fid.x}" y="{fid.y}" width="{fid.size}" height="{fid.size}" fill="#000000"/>'
        )

    # Üst 3 bölge — quiet zone altında.
    top = FID_INSET_MM + FID_SIZE_MM + QUIET_MM + 1.0
    left_x, left_w = MARGIN_X_MM, 64.0
    mid_x, mid_w = 92.0, 66.0
    qr_x = CONTENT_RIGHT_MM - QR_SIZE_MM - 0.6
    qr_y = top

    shown = (title or "4. Sınıf Deneme Sınavı").strip()
    title_x = left_x
    if logo_href:
        parts.append(
            f'<image href="{_xml(logo_href)}" x="{left_x}" y="{top - 0.4}" '
            f'width="7.2" height="7.2" preserveAspectRatio="xMidYMid meet"/>'
        )
        title_x = left_x + 8.4
    parts.append(
        f'<rect x="{title_x}" y="{top}" width="{mid_x + mid_w - title_x}" height="6.2" fill="{INK}"/>'
    )
    parts.append(
        f'<text x="{title_x + 2}" y="{top + 4.3}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="3.2" font-weight="700" fill="#fff">{_xml(shown)[:42]}</text>'
    )

    # a) Sol: yalnızca el yazısı satırları — 4. sınıf için iri punto ve uzun çizgi
    hy = top + 10.0
    box_top = top + 7.0
    left_rows = (
        ("Öğrenci Adı Soyadı:", 31.8),
        ("Sınıfı / Şubesi:", 23.4),
        ("Okulu:", 11.5),
        ("Veli Cep Tel:", 20.5),
    )
    for i, (lab, lead) in enumerate(left_rows):
        y = hy + i * 7.5
        parts.append(
            f'<text x="{left_x}" y="{y}" font-family="Arial, Helvetica, sans-serif" '
            f'font-size="3.2" font-weight="600" fill="{INK}">{lab}</text>'
        )
        if lab.startswith("Veli"):
            parts.append(
                f'<text x="{left_x + lead}" y="{y}" font-family="Arial, Helvetica, sans-serif" '
                f'font-size="3.2" fill="{INK}">0 (5__) ___ __ __</text>'
            )
        else:
            parts.append(
                f'<line x1="{left_x + lead}" y1="{y + 0.9}" x2="{left_x + left_w}" y2="{y + 0.9}" '
                f'stroke="{INK}" stroke-width="0.45"/>'
            )

    # b) Orta: kitapçık türü + örnek kodlama
    parts.append(
        f'<rect x="{mid_x}" y="{box_top}" width="{mid_w}" height="27.6" fill="none" '
        f'stroke="{INK}" stroke-width="0.4"/>'
    )
    parts.append(
        f'<rect x="{mid_x}" y="{box_top}" width="{mid_w}" height="4.4" fill="{INK}"/>'
    )
    parts.append(
        f'<text x="{mid_x + mid_w / 2}" y="{box_top + 3.2}" text-anchor="middle" '
        f'font-family="Arial, Helvetica, sans-serif" font-size="2.4" font-weight="700" fill="#fff">'
        "KİTAPÇIK TÜRÜ</text>"
    )
    marked_kind = (booklet_kind or "").strip().upper()
    for letter, (cx, cy) in booklet_kind_centers().items():
        parts.append(
            _bubble(
                cx,
                cy,
                letter,
                filled=letter == marked_kind,
                radius=2.5,
                font_size=2.0,
            )
        )
    parts.append(
        f'<text x="{mid_x + 2}" y="{box_top + 16.6}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="2.1" font-weight="700" fill="{INK}">ÖRNEK KODLAMA</text>'
    )
    # Doğru: tam dolu
    parts.append(
        f'<circle cx="{mid_x + 8}" cy="{box_top + 22.4}" r="2.5" fill="#222" stroke="{INK}" stroke-width="0.4"/>'
    )
    parts.append(
        f'<text x="{mid_x + 12.2}" y="{box_top + 23.2}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="2.0" fill="{INK_DARK}">Doğru</text>'
    )
    # Yanlış: çarpı
    wx, wy = mid_x + 32, box_top + 22.4
    parts.append(
        f'<circle cx="{wx}" cy="{wy}" r="2.5" fill="none" stroke="{INK}" stroke-width="0.4"/>'
    )
    parts.append(
        f'<line x1="{wx - 1.6}" y1="{wy - 1.6}" x2="{wx + 1.6}" y2="{wy + 1.6}" '
        f'stroke="#444" stroke-width="0.45"/>'
    )
    parts.append(
        f'<line x1="{wx + 1.6}" y1="{wy - 1.6}" x2="{wx - 1.6}" y2="{wy + 1.6}" '
        f'stroke="#444" stroke-width="0.45"/>'
    )
    parts.append(
        f'<text x="{wx + 4}" y="{box_top + 23.2}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="2.0" fill="{INK_DARK}">Yanlış</text>'
    )

    # c) Sağ: QR 25×25
    parts.append(
        f'<rect x="{qr_x - 0.6}" y="{qr_y - 0.6}" width="{QR_SIZE_MM + 1.2}" '
        f'height="{QR_SIZE_MM + 1.2}" fill="none" stroke="{INK}" stroke-width="0.4"/>'
    )
    parts.append(_qr_block(qr_url, qr_x, qr_y, QR_SIZE_MM))
    parts.append(
        f'<text x="{qr_x + QR_SIZE_MM / 2}" y="{qr_y + QR_SIZE_MM + 4.2}" text-anchor="middle" '
        f'font-family="Arial, Helvetica, sans-serif" font-size="2.05" font-weight="700" fill="{INK}">'
        "Kamerayla Okut,</text>"
    )
    parts.append(
        f'<text x="{qr_x + QR_SIZE_MM / 2}" y="{qr_y + QR_SIZE_MM + 7.2}" text-anchor="middle" '
        f'font-family="Arial, Helvetica, sans-serif" font-size="2.05" font-weight="700" fill="{INK}">'
        "Anında Karneni Gör</text>"
    )

    n_cols = max(1, len(layout.groups))
    usable = BUBBLE_RIGHT_MM - MARGIN_X_MM
    gap = _col_gap_mm(n_cols)
    col_w = (usable - gap * (n_cols - 1)) / n_cols
    local_no = local_numbers_by_subject(question_count, groups)
    header_font = 2.15 if col_w >= 27.0 else 1.68
    num_font = 2.7 if n_cols < 6 else 2.25

    # Zebra + başlık; timing yalnızca dış kenarda
    last_col = n_cols - 1
    for col, ((name, nums), header) in enumerate(zip(layout.groups, layout.headers)):
        x0 = MARGIN_X_MM + col * (col_w + gap)
        _hname, _hx, hyy, width = header
        if name:
            parts.append(
                f'<rect x="{x0}" y="{hyy - 4.0}" width="{width - 0.8}" height="5.6" fill="{INK}"/>'
            )
            parts.append(
                f'<text x="{x0 + (width - 0.8) / 2}" y="{hyy}" text-anchor="middle" '
                f'font-family="Arial, Helvetica, sans-serif" font-size="{header_font}" font-weight="700" fill="#fff">'
                f"{_xml(_tr_upper(name))}</text>"
            )
        for row, n in enumerate(nums):
            y = layout.centers[n]["A"][1]
            if (row + 1) % 5 == 0:
                parts.append(
                    f'<rect x="{x0}" y="{y - layout.q_pitch / 2}" width="{col_w - 0.6}" '
                    f'height="{layout.q_pitch}" fill="{ZEBRA}"/>'
                )
            if col == 0:
                parts.append(
                    f'<rect x="23.2" y="{y - 0.28}" width="{TIMING_W_MM}" height="0.56" fill="#000000"/>'
                )
            if col == last_col:
                parts.append(
                    f'<rect x="{RIGHT_TIMING_X}" y="{y - 0.28}" width="{TIMING_W_MM}" height="0.56" fill="#000000"/>'
                )

    for n, opts in layout.centers.items():
        first = opts["A"]
        num_x = first[0] - layout.radius - 0.45
        if n_cols < 6:
            num_dx = min(5.4, max(3.8, first[0] - MARGIN_X_MM - 1.4))
            num_x = first[0] - num_dx
        parts.append(
            f'<text x="{num_x}" y="{first[1] + 1.05}" text-anchor="end" '
            f'font-family="Arial, Helvetica, sans-serif" font-size="{num_font}" font-weight="700" fill="{INK}">'
            f"{local_no.get(n, n)}</text>"
        )
        marked = (filled.get(n) or "").upper()
        for letter, (x, y) in opts.items():
            parts.append(
                _bubble(x, y, letter, filled=letter == marked, radius=layout.radius, font_size=1.85)
            )

    warn_top = PAGE_H_MM - FID_INSET_MM - FID_SIZE_MM - QUIET_MM - 7.4
    parts.append(
        f'<rect x="{MARGIN_X_MM}" y="{warn_top}" width="{CONTENT_RIGHT_MM - MARGIN_X_MM}" '
        f'height="7.0" fill="none" stroke="{INK}" stroke-width="0.35"/>'
    )
    parts.append(
        f'<text x="{PAGE_W_MM / 2}" y="{warn_top + 2.8}" text-anchor="middle" '
        f'font-family="Arial, Helvetica, sans-serif" font-size="2.05" fill="{INK_DARK}">'
        "Kodlamaları yumuşak uçlu kurşun kalemle taşmadan yapınız.</text>"
    )
    parts.append(
        f'<text x="{PAGE_W_MM / 2}" y="{warn_top + 5.6}" text-anchor="middle" '
        f'font-family="Arial, Helvetica, sans-serif" font-size="2.05" fill="{INK_DARK}">'
        "Telefon kamerasıyla okuturken formun 4 köşesindeki siyah karelerin ekrana tam sığdığından emin olunuz."
        "</text>"
    )
    parts.append("</svg>")
    return "".join(parts)


def _bubble(
    x: float,
    y: float,
    label: str,
    *,
    filled: bool,
    radius: float = BUBBLE_R_MM,
    label_dx: float = 0.0,
    font_size: float = 2.0,
) -> str:
    fill = "#000000" if filled else "none"
    letter_fill = "#ffffff" if filled else LETTER
    opacity = "1" if filled else "0.6"
    return (
        f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}" '
        f'stroke="{INK}" stroke-width="0.4"/>'
        f'<text x="{x + label_dx}" y="{y + font_size * 0.35}" text-anchor="middle" '
        f'font-family="Arial, Helvetica, sans-serif" font-size="{font_size}" '
        f'font-weight="400" fill="{letter_fill}" fill-opacity="{opacity}">{label}</text>'
    )


def _xml(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
