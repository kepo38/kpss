"""PDF kırmada atlanan soruları toplar ve yarım kalan yanıtı kurtarır."""

from __future__ import annotations

import json
import re

from .constants import MAX_QUESTIONS

_GAP = re.compile(r"[\s,]*")


class IngestResult(list):
    """Kaydedilen sorular + kullanıcıya gösterilecek uyarılar."""

    def __init__(self, items=(), warnings=()):
        super().__init__(items)
        self.warnings = list(warnings)


def salvage_rows(raw: str) -> list[dict]:
    """Yarıda kesilen JSON'dan tamamlanmış soru nesnelerini alır."""
    text = raw or ""
    start = text.find("[")
    if start < 0:
        return []
    decoder = json.JSONDecoder()
    rows, pos = [], start + 1
    while True:
        pos = _GAP.match(text, pos).end()
        if pos >= len(text) or text[pos] != "{":
            return rows
        try:
            row, pos = decoder.raw_decode(text, pos)
        except json.JSONDecodeError:
            return rows
        rows.append(row)


def limit_warning(total: int, cap: int | None = None) -> list[str]:
    limit = MAX_QUESTIONS if cap is None else cap
    if total <= limit:
        return []
    return [
        f"{total - limit} soru atlandı: tek seferde en fazla {limit} soru alınır. "
        "Kalan sorular için dosyanın o bölümünü ayrı yükleyin."
    ]


def unmatched_warning(rows: list[dict]) -> list[str]:
    if not rows:
        return []
    names = ", ".join(dict.fromkeys(str(r.get("ders") or "dersi belirsiz") for r in rows))
    sample = " ".join(str(rows[0].get("stem") or "").split())[:60]
    return [
        f"{len(rows)} soru bu sınıfın dersleriyle eşleşmediği için atlandı ({names}). "
        f"Örnek: «{sample}». Doğru sınıfın havuzunda olduğunuzu kontrol edin."
    ]
