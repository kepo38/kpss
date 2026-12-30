"""Veli — karekod + kamera ile optik form, konu analizli karne."""

from __future__ import annotations

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from content.models import PrintExam, PrintExamItem
from content.svg_sanitize import sanitize_figure_svg

from .grading import grade_print_exam, solution_media_urls
from .karne_access import karne_key, scan_for_key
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
                    scan_key=karne_key(scan),
                )
    return render(
        request,
        "print_exam/scan.html",
        {
            "exam": exam,
            "error": error,
        },
    )


def parent_karne(request: HttpRequest, token: str, scan_key: str) -> HttpResponse:
    exam = _published_exam(token)
    scan = scan_for_key(exam, scan_key)
    report = scan.topic_report or grade_print_exam(
        exam, scan.answers or {}, booklet_kind=scan.booklet_kind or "A"
    )
    return render(
        request,
        "print_exam/karne.html",
        {"exam": exam, "scan": scan, "scan_key": scan_key, "report": report},
    )


def parent_solution(
    request: HttpRequest, token: str, scan_key: str, number: int
) -> HttpResponse:
    exam = _published_exam(token)
    scan = scan_for_key(exam, scan_key)
    report = scan.topic_report or {}
    qrow = next(
        (row for row in report.get("questions") or [] if row.get("number") == number),
        None,
    )
    lookup_no = (qrow or {}).get("item_number") or number
    pid = (qrow or {}).get("public_id")
    item = get_object_or_404(
        PrintExamItem.objects.select_related(
            "question", "question__topic", "question__topic__subject"
        ),
        exam=exam,
        **({"question__public_id": pid} if pid else {"number": lookup_no}),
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
            "scan_key": scan_key,
            "item": item,
            "question": q,
            "qrow": qrow,
            "media_urls": media,
            "figure_svg": sanitize_figure_svg(q.solution_figure_svg or ""),
        },
    )
