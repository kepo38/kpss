"""Uzun adresler için karekod sürüm 6–11 tabloları (ECC M)."""

# Sürüm → (veri kod sözcüğü, blok başına hata düzeltme, blok sayısı)
M_EXT = {
    6: (108, 16, 4),
    7: (124, 18, 4),
    8: (154, 22, 4),
    9: (182, 22, 5),
    10: (216, 26, 5),
    11: (254, 30, 5),
}
ALIGN_EXT = {
    6: (34,),
    7: (22, 38),
    8: (24, 42),
    9: (26, 46),
    10: (28, 50),
    11: (30, 54),
}
REMAINDER_EXT = {6: 7, 7: 0, 8: 0, 9: 0, 10: 0, 11: 4}


def version_bits(version: int) -> int:
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return version << 12 | rem


def version_cells(version: int, n: int):
    """(x, y, bit) — sağ üst ve sol alt sürüm blokları."""
    if version < 7:
        return
    bits = version_bits(version)
    for i in range(18):
        bit = (bits >> i) & 1
        a, b = n - 11 + i % 3, i // 3
        yield a, b, bit
        yield b, a, bit
