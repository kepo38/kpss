"""Byte-mode QR (ECC M, sürüm 1–11) — harici paket yok, 100% K vektör/PNG."""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO

from PIL import Image

from .qr_ext import ALIGN_EXT, M_EXT, REMAINDER_EXT, version_cells

# Sürüm → (data_codewords, ec_per_block, blocks)
_M = {
    1: (16, 10, 1),
    2: (28, 16, 1),
    3: (44, 26, 1),
    4: (64, 18, 2),
    5: (86, 24, 2),
    **M_EXT,
}

_ALIGN = {
    1: (),
    2: (18,),
    3: (22,),
    4: (26,),
    5: (30,),
    **ALIGN_EXT,
}

_REMAINDER = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, **REMAINDER_EXT}

_EXP = [0] * 512
_LOG = [0] * 256


def _init_gf() -> None:
    x = 1
    for i in range(255):
        _EXP[i] = x
        _LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _EXP[i] = _EXP[i - 255]


_init_gf()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(nsym: int) -> list[int]:
    g = [1]
    for i in range(nsym):
        nxt = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            nxt[j] ^= _gf_mul(c, _EXP[i])
            nxt[j + 1] ^= c
        g = nxt
    return g[::-1]


def _rs_encode(data: list[int], nsym: int) -> list[int]:
    gen = _rs_generator(nsym)
    ecc = [0] * nsym
    for byte in data:
        factor = byte ^ ecc[0]
        ecc = ecc[1:] + [0]
        for j, g in enumerate(gen[1:]):
            ecc[j] ^= _gf_mul(g, factor)
    return ecc


def _capacity_bytes(version: int) -> int:
    data_cw = _M[version][0]
    # mode(4) + count(8) + terminator(4) ≈ 2 bytes overhead; pad rest
    return data_cw - (3 if version >= 10 else 2)


# "/optik/<en çok 16 karakter>/" payı düşülmüş en uzun veli kök adresi (bayt).
MAX_QR_BYTES = _capacity_bytes(max(_M))
MAX_BASE_URL = MAX_QR_BYTES - 24


def base_url_fits(url: str) -> bool:
    return len((url or "").encode("utf-8")) <= MAX_BASE_URL


def _choose_version(payload: bytes) -> int:
    n = len(payload)
    for v in sorted(_M):
        if n <= _capacity_bytes(v):
            return v
    raise ValueError("Karekod metni sürüm 11 kapasitesini aşıyor.")


def _encode_data(payload: bytes, version: int) -> list[int]:
    data_cw, _, _ = _M[version]
    bits: list[int] = []

    def push(value: int, width: int) -> None:
        for i in range(width - 1, -1, -1):
            bits.append((value >> i) & 1)

    push(0b0100, 4)
    push(len(payload), 16 if version >= 10 else 8)
    for b in payload:
        push(b, 8)
    push(0, min(4, data_cw * 8 - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    pad = (0xEC, 0x11)
    i = 0
    while len(bits) < data_cw * 8:
        push(pad[i % 2], 8)
        i += 1
    bits = bits[: data_cw * 8]
    return [
        sum(bits[i + k] << (7 - k) for k in range(8))
        for i in range(0, len(bits), 8)
    ]


def _interleave(data: list[int], version: int) -> list[int]:
    data_cw, ec_n, blocks = _M[version]
    block_data = data_cw // blocks
    extra = data_cw % blocks
    sizes = [block_data + (1 if i >= blocks - extra else 0) for i in range(blocks)]
    chunks: list[list[int]] = []
    eccs: list[list[int]] = []
    offset = 0
    for size in sizes:
        chunk = data[offset : offset + size]
        offset += size
        chunks.append(chunk)
        eccs.append(_rs_encode(chunk, ec_n))
    out: list[int] = []
    for i in range(max(sizes)):
        for chunk in chunks:
            if i < len(chunk):
                out.append(chunk[i])
    for i in range(ec_n):
        for ecc in eccs:
            out.append(ecc[i])
    return out


def _size(version: int) -> int:
    return 21 + 4 * (version - 1)


def _place_finder(grid: list[list[int]], x: int, y: int) -> None:
    n = len(grid)
    for dy in range(-1, 8):
        for dx in range(-1, 8):
            xx, yy = x + dx, y + dy
            if 0 <= xx < n and 0 <= yy < n:
                on = dx in (0, 6) or dy in (0, 6) or (1 < dx < 5 and 1 < dy < 5)
                if 0 <= dx <= 6 and 0 <= dy <= 6:
                    grid[yy][xx] = 1 if on else 0
                else:
                    grid[yy][xx] = 0


def _place_align(grid: list[list[int]], cx: int, cy: int) -> None:
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            on = abs(dx) == 2 or abs(dy) == 2 or (dx == 0 and dy == 0)
            grid[cy + dy][cx + dx] = 1 if on else 0


def _reserved(version: int) -> list[list[bool]]:
    n = _size(version)
    r = [[False] * n for _ in range(n)]

    def mark(x: int, y: int, w: int, h: int) -> None:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if 0 <= xx < n and 0 <= yy < n:
                    r[yy][xx] = True

    mark(0, 0, 9, 9)
    mark(n - 8, 0, 8, 9)
    mark(0, n - 8, 9, 8)
    mark(6, 0, 1, n)
    mark(0, 6, n, 1)
    for pos in _ALIGN[version]:
        centers = [6, *_ALIGN[version]]
        last = centers[-1]
        for cy in centers:
            for cx in centers:
                if (cx, cy) in {(6, 6), (6, last), (last, 6)}:
                    continue
                mark(cx - 2, cy - 2, 5, 5)
    mark(0, 8, 9, 1)
    mark(8, 0, 1, 9)
    mark(n - 8, 8, 8, 1)
    mark(8, n - 8, 1, 8)
    mark(8, 8, 1, 1)
    for x, y, _bit in version_cells(version, n):
        r[y][x] = True
    return r


def _mask_fn(mask: int):
    fns = [
        lambda x, y: (x + y) % 2 == 0,
        lambda x, y: y % 2 == 0,
        lambda x, y: x % 3 == 0,
        lambda x, y: (x + y) % 3 == 0,
        lambda x, y: (y // 2 + x // 3) % 2 == 0,
        lambda x, y: (x * y) % 2 + (x * y) % 3 == 0,
        lambda x, y: ((x * y) % 2 + (x * y) % 3) % 2 == 0,
        lambda x, y: ((x + y) % 2 + (x * y) % 3) % 2 == 0,
    ]
    return fns[mask]


def _format_bits(mask: int) -> int:
    data = (0b00 << 3) | mask  # ECC M
    bch = data << 10
    gen = 0b10100110111
    for i in range(14, 9, -1):
        if (bch >> i) & 1:
            bch ^= gen << (i - 10)
    return (data << 10 | bch) ^ 0b101010000010010


def _apply_format(grid: list[list[int]], mask: int) -> None:
    n = len(grid)
    bits = _format_bits(mask)
    coords_a = []
    for i in range(6):
        coords_a.append((8, i))
    coords_a.append((8, 7))
    coords_a.append((8, 8))
    coords_a.append((7, 8))
    for i in range(5, -1, -1):
        coords_a.append((i, 8))
    coords_b = []
    for i in range(n - 1, n - 9, -1):
        coords_b.append((i, 8))
    for i in range(n - 7, n):
        coords_b.append((8, i))
    for i in range(15):
        bit = (bits >> i) & 1
        x, y = coords_a[i]
        grid[y][x] = bit
        x, y = coords_b[i]
        grid[y][x] = bit
    grid[n - 8][8] = 1


def _penalty(grid: list[list[int]]) -> int:
    n = len(grid)
    score = 0
    for y in range(n):
        run = 1
        for x in range(1, n):
            if grid[y][x] == grid[y][x - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for x in range(n):
        run = 1
        for y in range(1, n):
            if grid[y][x] == grid[y - 1][x]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for y in range(n - 1):
        for x in range(n - 1):
            if grid[y][x] == grid[y][x + 1] == grid[y + 1][x] == grid[y + 1][x + 1]:
                score += 3
    pattern = (1, 0, 1, 1, 1, 0, 1)
    for y in range(n):
        row = grid[y]
        for x in range(n - 6):
            if tuple(row[x : x + 7]) == pattern:
                score += 40
    for x in range(n):
        col = [grid[y][x] for y in range(n)]
        for y in range(n - 6):
            if tuple(col[y : y + 7]) == pattern:
                score += 40
    dark = sum(sum(row) for row in grid)
    percent = abs((dark * 100) // (n * n) - 50) // 5
    score += percent * 10
    return score


def _blank_grid(version: int) -> tuple[list[list[int]], list[list[bool]]]:
    n = _size(version)
    grid = [[0] * n for _ in range(n)]
    reserved = _reserved(version)
    _place_finder(grid, 0, 0)
    _place_finder(grid, n - 7, 0)
    _place_finder(grid, 0, n - 7)
    for y in range(n):
        if not reserved[y][6] or y in range(7) or y >= n - 7:
            pass
        grid[y][6] = y % 2 == 0
        grid[6][y] = y % 2 == 0
    _place_finder(grid, 0, 0)
    _place_finder(grid, n - 7, 0)
    _place_finder(grid, 0, n - 7)
    aligns = _ALIGN[version]
    positions = [6, *aligns] if aligns else []
    n_mod = n
    for cy in positions:
        for cx in positions:
            if (cx, cy) in {(6, 6), (6, n_mod - 7), (n_mod - 7, 6)}:
                continue
            _place_align(grid, cx, cy)
    for x, y, bit in version_cells(version, n):
        grid[y][x] = bit
    return grid, reserved


def _place_data(grid: list[list[int]], reserved: list[list[bool]], codewords: list[int], mask: int) -> None:
    n = len(grid)
    bits: list[int] = []
    for cw in codewords:
        for i in range(7, -1, -1):
            bits.append((cw >> i) & 1)
    bits.extend([0] * _REMAINDER[int((n - 21) / 4) + 1])
    mask_at = _mask_fn(mask)
    idx = 0
    upward = True
    x = n - 1
    while x > 0:
        if x == 6:
            x -= 1
        ys = range(n - 1, -1, -1) if upward else range(n)
        for y in ys:
            for dx in (0, -1):
                xx = x + dx
                if reserved[y][xx]:
                    continue
                bit = bits[idx] if idx < len(bits) else 0
                idx += 1
                if mask_at(xx, y):
                    bit ^= 1
                grid[y][xx] = bit
        upward = not upward
        x -= 2


def qr_matrix(text: str) -> list[list[int]]:
    return [list(row) for row in _qr_matrix(text)]


@lru_cache(maxsize=64)
def _qr_matrix(text: str):
    payload = text.encode("utf-8")
    version = _choose_version(payload)
    data = _encode_data(payload, version)
    codewords = _interleave(data, version)
    best = None
    best_score = None
    for mask in range(8):
        grid, reserved = _blank_grid(version)
        _place_data(grid, reserved, codewords, mask)
        _apply_format(grid, mask)
        score = _penalty(grid)
        if best_score is None or score < best_score:
            best_score = score
            best = [row[:] for row in grid]
    assert best is not None
    return best


def qr_svg(text: str, *, module_mm: float = 0.64, color: str = "#000") -> str:
    matrix = qr_matrix(text)
    n = len(matrix)
    quiet = 4
    dim = n + quiet * 2
    size = dim * module_mm
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{size}mm" height="{size}mm" shape-rendering="crispEdges">'
        f'<rect width="{dim}" height="{dim}" fill="#fff"/>'
    ]
    for y, row in enumerate(matrix):
        for x, bit in enumerate(row):
            if bit:
                parts.append(
                    f'<rect x="{x + quiet}" y="{y + quiet}" width="1" height="1" fill="{color}"/>'
                )
    parts.append("</svg>")
    return "".join(parts)


def qr_png_bytes(text: str, *, scale: int = 8) -> bytes:
    matrix = qr_matrix(text)
    n = len(matrix)
    quiet = 4
    dim = (n + quiet * 2) * scale
    img = Image.new("1", (dim, dim), 1)
    px = img.load()
    for y, row in enumerate(matrix):
        for x, bit in enumerate(row):
            if not bit:
                continue
            x0 = (x + quiet) * scale
            y0 = (y + quiet) * scale
            for dy in range(scale):
                for dx in range(scale):
                    px[x0 + dx, y0 + dy] = 0
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
