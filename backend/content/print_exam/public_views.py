"""Veli — karekod + kamera ile optik form, konu analizli karne."""

from __future__ import annotations

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from content.models import PrintExam, PrintExamItem
from content.svg_sanitize import sanitize_figure_svg

from .grading import solution_media_urls
from .karne_access import karne_key, scan_for_key
from .karne_numbers import scan_report, solution_row
from .karne_share import whatsapp_share_url
from .print_options import resolved_print_options
from .scan_ingest import scan_from_upload


def _published_exam(token: str) -> PrintExam:
    exam = get_object_or_404(PrintExam, public_token=token)
    if not exam.is_published:
        raise Http404()
    return exam


def _karne_exam(request: HttpRequest, token: str) -> PrintExam:
    """Yayında olmayan denemenin karnesini yalnızca panel kullanıcısı açar."""
    user = request.user
    if user.is_active and user.is_staff:
        return get_object_or_404(PrintExam, public_token=token)
    return _published_exam(token)


def parent_scan(request: HttpRequest, token: str) -> HttpResponse:
    exam = _published_exam(token)
    error = ""
    student_name = booklet_kind = ""
    if request.method == "POST":
        upload = request.FILES.get("form_photo")
        student_name = (request.POST.get("student_name") or "").strip()[:120]
        booklet_kind = (request.POST.get("booklet_kind") or "").strip().upper()
        if not upload:
            error = "Formun fotoğrafını çekin veya yükleyin."
        else:
            try:
                scan = scan_from_upload(
                    exam, upload, student_name=student_name, booklet_kind=booklet_kind
                )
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
            "student_name": student_name,
            "booklet_kind": booklet_kind,
            "has_ab": bool(resolved_print_options(exam).get("make_ab_booklets")),
        },
    )


def parent_karne(request: HttpRequest, token: str, scan_key: str) -> HttpResponse:
    exam = _karne_exam(request, token)
    scan = scan_for_key(exam, scan_key)
    report = scan_report(exam, scan)
    return render(
        request,
        "print_exam/karne.html",
        {
            "exam": exam, "scan": scan, "scan_key": scan_key, "report": report,
            "share_url": whatsapp_share_url(request, exam, scan, scan_key, report),
        },
    )


def parent_solution(
    request: HttpRequest, token: str, scan_key: str, number: int
) -> HttpResponse:
    exam = _karne_exam(request, token)
    scan = scan_for_key(exam, scan_key)
    qrow = next(
        (row for row in scan_report(exam, scan).get("questions") or [] if row.get("number") == number),
        None,
    )
    if qrow is None:
        raise Http404()
    lookup_no = qrow.get("item_number") or number
    pid = qrow.get("public_id")
    item = get_object_or_404(
        PrintExamItem.objects.select_related(
            "question", "question__topic", "question__topic__subject", "question__scenario"
        ),
        exam=exam,
        **({"question__public_id": pid} if pid else {"number": lookup_no}),
    )
    q = item.question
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
            "row": solution_row(q, qrow),
            "media_urls": media,
            "figure_svg": sanitize_figure_svg(q.solution_figure_svg or ""),
        },
    )
