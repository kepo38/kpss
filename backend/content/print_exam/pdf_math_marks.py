"""PDF soru metnindeki basit işlem ve renkli şekilleri baskı işaretine çevirir."""

from __future__ import annotations

import re

from content.ocr_gemini import repair_json_latex_escapes

_JSON_CMDS = (
    "blacktriangledown",
    "blacktriangle",
    "blacksquare",
    "bigstar",
    "triangle",
    "times",
    "cdot",
    "frac",
    "hline",
    "begin",
    "end",
    "array",
    "color",
)
_JSON_CMD_RE = re.compile(rf"(?<!\\)\\({'|'.join(_JSON_CMDS)})\b")

_CONTROL = (
    ("\x08lacktriangledown", r"\blacktriangledown"),
    ("\x08lacktriangle", r"\blacktriangle"),
    ("\x08lacksquare", r"\blacksquare"),
    ("\x08igstar", r"\bigstar"),
)

_COLOR_ALIAS = {
    "mavi": "blue",
    "blue": "blue",
    "kirmizi": "red",
    "kırmızı": "red",
    "red": "red",
    "yesil": "green",
    "yeşil": "green",
    "green": "green",
    "turuncu": "orange",
    "orange": "orange",
}

_UNICODE = {
    "▼": r"\blacktriangledown",
    "▽": r"\triangledown",
    "▲": r"\blacktriangle",
    "△": r"\triangle",
    "■": r"\blacksquare",
    "□": r"\square",
    "★": r"\bigstar",
    "☆": r"\star",
}

_CMD = r"\\(?:blacktriangledown|blacktriangle|blacksquare|bigstar|triangledown|triangle|square|star)"
_BARE_CMD = re.compile(rf"(?<!\$)({_CMD})(?!\$)")
_COLOR_TAG = re.compile(
    r"\{(mavi|blue|kirmizi|kırmızı|red|yesil|yeşil|green|turuncu|orange)\}"
    r"([\s\S]+?)"
    r"\{/(?:mavi|blue|kirmizi|kırmızı|red|yesil|yeşil|green|turuncu|orange)\}",
    re.IGNORECASE,
)
_MATH = re.compile(r"\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$")
_UNICODE_RE = re.compile("[" + "".join(_UNICODE) + "]")


def prepare_json_text(text: str) -> str:
    """Tek kaçışlı LaTeX komutunu JSON'un yutmaması için çiftler."""
    src = repair_json_latex_escapes(text or "")
    return _JSON_CMD_RE.sub(lambda m: "\\\\" + m.group(1), src)


def repair_mark_text(text: str) -> str:
    src = repair_json_latex_escapes(text or "")
    for bad, good in _CONTROL:
        src = src.replace(bad, good)
    return src


def _wrap_cmd(cmd: str) -> str:
    return cmd if cmd.startswith("$") else f"${cmd}$"


def _plain_symbol(inner: str) -> str:
    body = repair_mark_text(inner).strip()
    if body.startswith("$") and body.endswith("$"):
        body = body[1:-1].strip()
    if body in _UNICODE:
        return _UNICODE[body]
    return body


def _symbol_body(inner: str) -> str:
    body = _plain_symbol(inner)
    if re.fullmatch(_CMD, body):
        return _wrap_cmd(body)
    return body


def _color_name(raw: str) -> str:
    return _COLOR_ALIAS.get((raw or "").casefold(), "")


def _math_marks(tex: str) -> str:
    """$...$ içinde renk etiketi KaTeX'i bozar; \\color kullanılır."""

    def color_sub(match: re.Match) -> str:
        color = _color_name(match.group(1))
        if not color:
            return match.group(0)
        return "\\color{" + color + "}{" + _plain_symbol(match.group(2)) + "}"

    out = _COLOR_TAG.sub(color_sub, tex)
    return _UNICODE_RE.sub(lambda m: _UNICODE[m.group(0)], out)


def clean_pdf_text(text: str) -> str:
    """Kaçan satır sonunu ve şekilden kopan kısa etiketi düzeltir."""
    src = (text or "").replace("\r\n", "\n").replace("\\neq", "@@NEQ@@").replace("\\n", "\n").replace("@@NEQ@@", "\\neq")
    src = re.sub(
        r"\(([A-ZÇĞİÖŞÜ]{1,4})\s*\n\s*([A-ZÇĞİÖŞÜ]{1,3})\)",
        r"(\1\2)",
        src,
    )
    src = re.sub(
        r"\$\$\\begin\{array\}\{c\}\s*\\text\{Görsel\}\s*\\end\{array\}\$\$",
        "",
        src,
    )
    src = re.sub(r"\$\\succ\s*", "$", src)
    src = re.sub(r"[ \t]+\n", "\n", src)
    return src.strip()


def _cell_text(cell: str) -> str:
    body = (cell or "").strip()
    body = re.sub(r"\\text\{([^{}]*)\}", r"\1", body)
    body = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\1/\2", body)
    body = body.replace("\\dots", "…").replace("\\hline", "").strip()
    return body


def array_to_pipe_table(text: str) -> str:
    """Basit LaTeX tabloyu baskının okuduğu | satırına çevirir."""
    src = text or ""

    def repl(match: re.Match) -> str:
        spec = match.group(1)
        body = match.group(2)
        if "|" not in spec and "&" not in body:
            return match.group(0)
        rows = []
        for raw in re.split(r"\\\\", body):
            line = raw.replace("\\hline", "").strip()
            if not line or line in {"\\hline"}:
                continue
            cells = [_cell_text(c) for c in line.split("&")]
            if any(cells):
                rows.append("| " + " | ".join(cells) + " |")
        return "\n".join(rows) if rows else match.group(0)

    return re.sub(
        r"\$\$?\\begin\{array\}\{([^}]*)\}(.*?)\\end\{array\}\$\$?",
        repl,
        src,
        flags=re.S,
    )


def normalize_math_marks(text: str) -> str:
    """Renkli üçgen, kare ve yıldızı baskının okuduğu işarete indirger."""
    src = array_to_pipe_table(clean_pdf_text(repair_mark_text(text or "")))
    if not src:
        return src

    def math_sub(match: re.Match) -> str:
        if match.group(1) is not None:
            return "$$" + _math_marks(match.group(1)) + "$$"
        return "$" + _math_marks(match.group(2)) + "$"

    src = _MATH.sub(math_sub, src)
    held: list[str] = []

    def hold(match: re.Match) -> str:
        held.append(match.group(0))
        return f"@@M{len(held) - 1}@@"

    src = _MATH.sub(hold, src)

    def color_sub(match: re.Match) -> str:
        color = _color_name(match.group(1))
        if not color:
            return match.group(0)
        return "{" + color + "}" + _symbol_body(match.group(2)) + "{/" + color + "}"

    src = _COLOR_TAG.sub(color_sub, src)
    src = _UNICODE_RE.sub(lambda m: _wrap_cmd(_UNICODE[m.group(0)]), src)
    src = _BARE_CMD.sub(lambda m: _wrap_cmd(m.group(1)), src)
    for i, chunk in enumerate(held):
        src = src.replace(f"@@M{i}@@", chunk)
    return src


def normalize_row_marks(row: dict) -> dict:
    out = dict(row)
    out["stem"] = normalize_math_marks(str(row.get("stem") or ""))
    opts = dict(row.get("options") or {})
    out["options"] = {k: normalize_math_marks(str(v or "")) for k, v in opts.items()}
    if row.get("cozum"):
        out["cozum"] = normalize_math_marks(str(row.get("cozum") or ""))
    return out
