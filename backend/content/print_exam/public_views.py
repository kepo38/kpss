"""Veli — karekod + kamera ile optik form, konu analizli karne."""

from __future__ import annotations

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from content.models import PrintExam, PrintExamItem, PrintExamScan
from content.svg_sanitize import sanitize_figure_svg

from .grading import grade_print_exam, solution_media_urls
from .scan_ingest import scan_from_upload


def _published_exam(token: str) -> PrintExam:
    exam = get_object_or_404(PrintExam, public_token=token)
    if not exam.is_published:
        raise Http404()
    return exam


def parent_scan(request: HttpRequest, token: str) -> HttpResponse:
    exam = _published_exam(token)
    error = ""
    if request.method == "POST":
        upload = request.FILES.get("form_photo")
        student_name = (request.POST.get("student_name") or "").strip()[:120]
        if not upload:
            error = "Formun fotoğrafını çekin veya yükleyin."
        else:
            try:
                scan = scan_from_upload(exam, upload, student_name=student_name)
            except ValueError as exc:
                error = str(exc)
                scan = None
            if scan is not None:
                return redirect(
                    "print_exam_parent_karne",
                    token=exam.public_token,
                    scan_id=scan.pk,
                )
    return render(
        request,
        "print_exam/scan.html",
        {
            "exam": exam,
            "error": error,
        },
    )


def parent_karne(request: HttpRequest, token: str, scan_id: int) -> HttpResponse:
    exam = _published_exam(token)
    scan = get_object_or_404(PrintExamScan, pk=scan_id, exam=exam)
    report = scan.topic_report or grade_print_exam(
        exam, scan.answers or {}, booklet_kind=scan.booklet_kind or "A"
    )
    return render(
        request,
        "print_exam/karne.html",
        {"exam": exam, "scan": scan, "report": report},
    )


def parent_solution(
    request: HttpRequest, token: str, scan_id: int, number: int
) -> HttpResponse:
    exam = _published_exam(token)
    scan = get_object_or_404(PrintExamScan, pk=scan_id, exam=exam)
    report = scan.topic_report or {}
    qrow = next(
        (row for row in report.get("questions") or [] if row.get("number") == number),
        None,
    )
    lookup_no = (qrow or {}).get("item_number") or number
    item = get_object_or_404(
        PrintExamItem.objects.select_related(
            "question", "question__topic", "question__topic__subject"
        ),
        exam=exam,
        number=lookup_no,
    )
    q = item.question
    report = scan.topic_report or {}
    qrow = next(
        (row for row in report.get("questions") or [] if row.get("number") == number),
        None,
    )
    media = solution_media_urls(q.solution or "")
    return render(
        request,
        "print_exam/solution.html",
        {
            "exam": exam,
            "scan": scan,
            "item": item,
            "question": q,
            "qrow": qrow,
            "media_urls": media,
            "figure_svg": sanitize_figure_svg(q.solution_figure_svg or ""),
        },
    )
