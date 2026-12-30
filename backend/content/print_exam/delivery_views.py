"""Panel — kurum teslim paketi."""

from __future__ import annotations

import io
import zipfile

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from content.models import PrintExam
from content.svg_sanitize import sanitize_figure_svg

from .booklet import booklet_questions, parent_scan_url
from .delivery import (
    TXT_PREFIX,
    booklet_kinds,
    build_key_txt,
    build_outcome_xlsx,
    delivery_name,
    delivery_rows,
    delivery_status,
    freeze_order,
    has_solution,
    is_local_url,
    key_lines,
    solution_links,
    subject_ranges,
)
from .qr import qr_svg
from .xlsx_writer import XLSX_TYPE

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _prefix(request) -> str:
    return "" if request.GET.get("bicim") == "sade" else TXT_PREFIX


def _file(data: bytes, name: str, content_type: str) -> HttpResponse:
    response = HttpResponse(data, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "no-store"
    return response


@login_required
@staff_required
def panel_print_exam_delivery(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    rows = delivery_rows(exam)
    grade = 3 if int(exam.grade or 4) == 3 else 4
    scan_url = parent_scan_url(exam, request)
    return render(
        request,
        "panel/print_exam_delivery.html",
        {
            "page_title": "Kurum teslim paketi",
            "exam": exam,
            "ilkokul_grade": grade,
            "sinif_qs": "?sinif=3" if grade == 3 else "",
            "status": delivery_status(exam, rows),
            "kinds": booklet_kinds(exam),
            "rows": rows,
            "ranges": subject_ranges(rows),
            "key_text": "\n".join(key_lines(rows)),
            "txt_prefix": TXT_PREFIX,
            "scan_url": scan_url,
            "local_qr": is_local_url(scan_url),
        },
    )


@login_required
@staff_required
@require_POST
def panel_print_exam_delivery_freeze(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam = get_object_or_404(PrintExam, pk=exam_id)
    freeze_order(exam)
    messages.success(request, "Mevcut soru sırası sabitlendi.")
    return redirect("panel_print_exam_delivery", exam_id=exam.pk)


def _ready_or_back(request, exam_id):
    exam = get_object_or_404(PrintExam, pk=exam_id)
    rows = delivery_rows(exam)
    if not delivery_status(exam, rows)["ready"]:
        messages.error(request, "Teslim dosyaları için önce eksikleri giderin.")
        return exam, None
    return exam, rows


@login_required
@staff_required
def panel_print_exam_delivery_file(request: HttpRequest, exam_id: int, kind: str) -> HttpResponse:
    if kind not in {"excel", "txt", "zip"}:
        raise Http404
    exam, rows = _ready_or_back(request, exam_id)
    if rows is None:
        return redirect("panel_print_exam_delivery", exam_id=exam.pk)
    name = delivery_name(exam)
    xlsx_name = f"{name}-kazanim-tablosu.xlsx"
    txt_name = f"{name}-cevap-anahtari.txt"
    if kind == "excel":
        return _file(build_outcome_xlsx(exam, rows), xlsx_name, XLSX_TYPE)
    if kind == "txt":
        return _file(build_key_txt(rows, _prefix(request)), txt_name, "text/plain; charset=us-ascii")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{name}/{xlsx_name}", build_outcome_xlsx(exam, rows))
        zf.writestr(f"{name}/{txt_name}", build_key_txt(rows, _prefix(request)))
    return _file(buf.getvalue(), f"{name}-kurum-verileri.zip", "application/zip")


def _qr(url: str) -> str:
    try:
        return qr_svg(url, module_mm=0.5)
    except ValueError:
        return ""


@login_required
@staff_required
def panel_print_exam_delivery_solutions(request: HttpRequest, exam_id: int) -> HttpResponse:
    exam, rows = _ready_or_back(request, exam_id)
    if rows is None:
        return redirect("panel_print_exam_delivery", exam_id=exam.pk)
    kind = "B" if request.GET.get("kitapcik") == "B" and "B" in booklet_kinds(exam) else "A"
    answers = [r for r in rows if r["kind"] == kind]
    sections: list[dict] = []
    for row, info in zip(booklet_questions(exam, kind), answers):
        q = row["question"]
        svg = (q.solution_figure_svg or "").strip()
        row.update(
            answer=info["answer"],
            subtopic=info["subtopic"],
            has_solution=has_solution(q),
            solution_svg=sanitize_figure_svg(svg) if svg else "",
            links=[{"url": url, "qr": _qr(url)} for url in solution_links(q)],
            image_box=None,
            image_2_box=None,
        )
        if not sections or sections[-1]["subject"] != row["subject"]:
            sections.append({"subject": row["subject"], "rows": []})
        sections[-1]["rows"].append(row)
    return render(
        request,
        "panel/print_exam_delivery_solutions.html",
        {
            "exam": exam,
            "kind": kind,
            "kinds": booklet_kinds(exam),
            "sections": sections,
            "total": len(answers),
            "file_name": delivery_name(exam),
        },
    )
