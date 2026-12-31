"""PDF kırmada aynı sınıfın havuzunda zaten bulunan soruları bulur."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from .bank import ilkokul_questions

_FOLD = str.maketrans("çğıöşüâîû−–×·÷:", "cgiosuaiu--**//")
_NEAR = 0.95
_WORD_NEAR = 0.7
_MIN_NEAR_LEN = 60


def _key(text: str) -> str:
    """Biçim ve boşluk farklarını atar; işlem işaretlerini korur (2+3 ≠ 2-3)."""
    s = unicodedata.normalize("NFKC", text or "")
    s = re.sub(r"<!--.*?-->|\{/?(?:green|red|blue|orange)\}|</?u>", " ", s, flags=re.S)
    s = s.replace("İ", "i").lower().replace("\u0307", "").translate(_FOLD)
    s = re.sub(r"\\(?:times|cdot)", "×", s).replace("\\div", "÷").translate(_FOLD)
    s = s.replace("**", "")
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    s = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", s)
    return re.sub(r"[^a-z0-9+\-*/=<>%.^]+", " ", s).strip()


def _compact(text: str) -> str:
    return text.replace(" ", "")


def _marks(text: str) -> list[str]:
    return re.findall(r"\d+|[+\-*/=<>%^]", text)


def _near(a: str, b: str) -> bool:
    if min(len(a), len(b)) < _MIN_NEAR_LEN or _marks(a) != _marks(b):
        return False
    m = SequenceMatcher(None, a, b, autojunk=False)
    if m.real_quick_ratio() < _NEAR or m.quick_ratio() < _NEAR or m.ratio() < _NEAR:
        return False
    wa, wb = a.split(), b.split()
    for op, i1, i2, j1, j2 in SequenceMatcher(None, wa, wb, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        left, right = "".join(wa[i1:i2]), "".join(wb[j1:j2])
        # "doğrudur" / "yanlıştır" gibi tek sözcük farkı ayrı sorudur.
        if not left or not right or SequenceMatcher(None, left, right).ratio() < _WORD_NEAR:
            return False
    return True


class DuplicateIndex:
    def __init__(self, grade: int):
        self._by_options: dict[tuple, list[tuple[str, int | None]]] = {}
        self.found: list[int] = []
        self.repeated = 0
        rows = ilkokul_questions(grade).order_by("-is_published", "id").values_list(
            "pk", "stem", "stem_below", "option_a", "option_b", "option_c", "option_d"
        )
        for pk, stem, below, *opts in rows.iterator():
            self._add(f"{stem or ''} {below or ''}", opts, pk)

    @staticmethod
    def _opts(options) -> tuple:
        return tuple(sorted(k for k in (_compact(_key(str(o or ""))) for o in options) if k))

    def _add(self, stem, options, pk):
        self._by_options.setdefault(self._opts(options), []).append((_key(stem), pk))

    def remember(self, stem: str, options: dict) -> None:
        self._add(stem, [options.get(c) for c in "ABCD"], None)

    def check(self, stem: str, options: dict) -> bool:
        """Tekrarsa kaydeder ve True döner."""
        opts = [options.get(c) for c in "ABCD"]
        key = _key(stem)
        for other, pk in self._by_options.get(self._opts(opts), []):
            if _compact(other) == _compact(key) or _near(other, key):
                if pk is None or pk in self.found:
                    self.repeated += 1
                else:
                    self.found.append(pk)
                return True
        return False

    def existing(self, grade: int) -> list:
        by_pk = {q.pk: q for q in ilkokul_questions(grade).filter(pk__in=self.found)}
        return [by_pk[pk] for pk in self.found if pk in by_pk]

    def warnings(self, reused: int = 0) -> list[str]:
        out = []
        if self.found:
            text = f"{len(self.found)} soru havuzda zaten var; yeniden eklenmedi."
            if reused:
                text += f" Bunlardan {reused} tanesi kitapçığa alındı."
            out.append(text)
        if self.repeated:
            out.append(f"{self.repeated} soru dosyada birden fazla geçtiği için bir kez alındı.")
        return out
