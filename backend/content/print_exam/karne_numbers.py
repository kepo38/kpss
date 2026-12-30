"""Karnede kitapçıktaki gibi ders içi soru numarası gösterir."""

from __future__ import annotations

import copy


def with_local_numbers(report: dict) -> dict:
    """Eski kayıtlar dahil, kayıtlı karneden ders içi numaraları türetir."""
    out = copy.deepcopy(report or {})
    counters: dict[str, int] = {}
    local: dict[int, int] = {}
    for row in out.get("questions") or []:
        subject = row.get("subject") or ""
        counters[subject] = counters.get(subject, 0) + 1
        row["local_number"] = counters[subject]
        local[row.get("number")] = counters[subject]
    for group in ("subjects", "topics"):
        for row in out.get(group) or []:
            row["wrong_local"] = [local.get(n, n) for n in row.get("wrong_numbers") or []]
    return out


def scan_report(exam, scan) -> dict:
    from .grading import grade_print_exam

    report = scan.topic_report or grade_print_exam(
        exam, scan.answers or {}, booklet_kind=scan.booklet_kind or "A"
    )
    return with_local_numbers(report)


def solution_row(q, qrow: dict) -> dict:
    """Veli çözüm sayfasında soru, kitapçıktaki şık ve çizimle gösterilir."""
    from .booklet import question_print_row

    scenario = q.scenario.stem if q.scenario_id and q.scenario else ""
    return question_print_row(
        q, display_number=qrow["local_number"], scenario_stem=scenario
    )
