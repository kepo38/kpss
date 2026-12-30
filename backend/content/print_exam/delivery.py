"""Kurum teslim paketi: kazanım tablosu, TXT anahtar ve teslim öncesi kontroller."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from django.utils.text import slugify

from .answer_key import letter_for
from .assemble import ordered_items_for_booklet
from .difficulty import LEVEL_LABEL, MEDIUM
from .grading import solution_media_urls
from .layout import _store, _write, packed_signature
from .pack import order_signature
from .print_options import resolved_print_options
from .week_lock import package_of
from .xlsx_writer import build_xlsx

TXT_PREFIX = "001"
HEADERS = [
    "Kitapçık Türü",
    "Ders Adı",
    "Soru Numarası",
    "Doğru Cevap",
    "Konu / Kazanım",
    "Zorluk Derecesi",
    "Genel Sıra",
    "A Kitapçığı Karşılığı",
    "Ünite",
    "Alt Konu",
]
WIDTHS = [15, 20, 15, 13, 70, 16, 12, 22, 36, 50]


def booklet_kinds(exam) -> list[str]:
    return ["A", "B"] if resolved_print_options(exam).get("make_ab_booklets") else ["A"]


def delivery_name(exam) -> str:
    code = (package_of(exam) or {}).get("exam_code")
    if code:
        return code
    slug = slugify((exam.title or "").replace("ı", "i").replace("İ", "I"))[:60]
    return f"{slug or 'deneme'}-{exam.pk}"


def has_solution(q) -> bool:
    return bool(
        (q.solution or "").strip() or q.solution_image or (q.solution_figure_svg or "").strip()
    )


def solution_links(q) -> list[str]:
    return list(dict.fromkeys(u.rstrip(".,;:)") for u in solution_media_urls(q.solution or "")))


def delivery_rows(exam) -> list[dict]:
    """Basılı kitapçıkla aynı sıra ve numaralar."""
    rows: list[dict] = []
    a_numbers: dict[int, int] = {}
    for kind in booklet_kinds(exam):
        last, local = None, 0
        for seq, item in enumerate(ordered_items_for_booklet(exam, kind), start=1):
            q = item.question
            subject = q.topic.subject.name
            if subject != last:
                last, local = subject, 0
            local += 1
            if kind == "A":
                a_numbers[q.pk] = local
            sub = (q.subtopic or "").strip()
            rows.append(
                {
                    "kind": kind,
                    "subject": subject,
                    "number": local,
                    "seq": seq,
                    "a_number": a_numbers.get(q.pk, local),
                    "answer": letter_for(exam, item.number, q.correct_option),
                    "topic": q.topic.name,
                    "subtopic": sub,
                    "outcome": f"{q.topic.name} - {sub}" if sub else q.topic.name,
                    "difficulty": LEVEL_LABEL.get(q.difficulty, LEVEL_LABEL[MEDIUM]),
                    "question": q,
                }
            )
    return rows


def _kind_rows(rows: list[dict], kind: str) -> list[dict]:
    return [r for r in rows if r["kind"] == kind]


def key_lines(rows: list[dict], prefix: str = TXT_PREFIX) -> list[str]:
    kinds = list(dict.fromkeys(r["kind"] for r in rows))
    return [
        f"{kind}{prefix}" + "".join(r["answer"] or "-" for r in _kind_rows(rows, kind))
        for kind in kinds
    ]


def build_key_txt(rows: list[dict], prefix: str = TXT_PREFIX) -> bytes:
    return ("\r\n".join(key_lines(rows, prefix)) + "\r\n").encode("ascii")


def subject_ranges(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    for r in _kind_rows(rows, "A"):
        if out and out[-1]["subject"] == r["subject"]:
            out[-1]["end"] = r["seq"]
            out[-1]["count"] += 1
        else:
            out.append({"subject": r["subject"], "start": r["seq"], "end": r["seq"], "count": 1})
    return out


def build_outcome_xlsx(exam, rows: list[dict]) -> bytes:
    table = [HEADERS] + [
        [r["kind"], r["subject"], r["number"], r["answer"], r["outcome"], r["difficulty"],
         r["seq"], r["a_number"], r["topic"], r["subtopic"]]
        for r in rows
    ]
    layout = [["Ders Adı", "Soru Sayısı", "TXT İlk Soru", "TXT Son Soru"]] + [
        [s["subject"], s["count"], s["start"], s["end"]] for s in subject_ranges(rows)
    ]
    info = [
        ["Alan", "Değer"],
        ["Deneme", exam.title],
        ["Kod", delivery_name(exam)],
        ["Sınıf", exam.get_grade_display()],
        ["Süre (dakika)", int(exam.duration_minutes or 0)],
        ["Soru Sayısı", len(_kind_rows(rows, "A"))],
        ["Kitapçık", " / ".join(booklet_kinds(exam))],
    ]
    sheets = [
        ("Kazanım Tablosu", table, WIDTHS),
        ("Ders Dağılımı", layout, [24, 13, 14, 14]),
        ("Deneme Bilgisi", info, [18, 60]),
    ]
    links = [
        [r["kind"], r["subject"], r["number"], url]
        for r in rows
        for url in solution_links(r["question"])
    ]
    if links:
        sheets.append(
            ("Çözüm Bağlantıları", [["Kitapçık Türü", "Ders Adı", "Soru Numarası", "Bağlantı"], *links],
             [15, 20, 15, 70])
        )
    return build_xlsx(sheets)


def pending_order_kinds(exam) -> list[str]:
    """Önizleme açılınca sırası hâlâ değişebilecek kitapçıklar."""
    if exam.is_published or not resolved_print_options(exam).get("auto_pack"):
        return []
    pending = []
    for kind in booklet_kinds(exam):
        sig = order_signature(i.question.public_id for i in ordered_items_for_booklet(exam, kind))
        if sig and sig != packed_signature(exam, kind):
            pending.append(kind)
    return pending


def freeze_order(exam) -> None:
    layout = _store(exam)
    packed = dict(layout["packed_sig"]) if isinstance(layout.get("packed_sig"), dict) else {}
    for kind in booklet_kinds(exam):
        packed[kind] = order_signature(
            i.question.public_id for i in ordered_items_for_booklet(exam, kind)
        )
    layout["packed_sig"] = packed
    _write(exam, layout)


def is_local_url(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower()
    if not host or host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def delivery_status(exam, rows: list[dict]) -> dict:
    def labels(items):
        return [f"{r['subject']} {r['number']}" for r in items]

    a_rows = _kind_rows(rows, "A")
    pending = pending_order_kinds(exam)
    missing_answers = labels(r for r in a_rows if not r["answer"])
    return {
        "count": len(a_rows),
        "pending": pending,
        "missing_answers": missing_answers,
        "missing_solutions": labels(r for r in a_rows if not has_solution(r["question"])),
        "missing_subtopics": labels(r for r in a_rows if not r["subtopic"]),
        "link_count": sum(1 for r in a_rows if solution_links(r["question"])),
        "ready": bool(a_rows) and not pending and not missing_answers,
    }


def apply_delivery_mode(mode: str, options: dict) -> str:
    """Kitapçık önizlemesini teslim için tek parçaya indirger."""
    if mode == "kitapcik":
        options.update(include_optical=False, include_answer_key=False, include_solutions=False)
    elif mode == "optik":
        options.update(
            include_front_cover=False, include_back_cover=False, include_optical=True,
            include_answer_key=False, include_solutions=False,
        )
    else:
        return ""
    options["auto_pack"] = False
    return mode
