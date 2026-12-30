"""Panel — 3 adımlı paket sihirbazı ve paket özeti."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from .constants import DEFAULT_DURATION_MINUTES, MAX_QUESTIONS
from .curriculum_weeks import (
    CALENDAR_GRADES,
    LAST_WEEK,
    TERM_END_WEEK,
    academic_months,
    calendar_tree,
    week_label,
)
from .mix_profiles import profile_choices
from .package_build import create_package, exam_package_info, group_exams, preview_plan
from .package_types import (
    PRODUCT_TYPES,
    REPORT_LABELS,
    PackageError,
    build_plan,
    product_cards,
    total_choices,
)

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)

_FIELDS = (
    "month", "count", "week_start", "week_end", "scope", "difficulty",
    "report_mode", "total", "duration", "school_name", "title", "allow_reuse",
)


def _current_month() -> int:
    return {9: 1, 10: 2, 11: 3, 12: 4, 1: 5, 2: 6, 3: 7, 4: 8, 5: 9, 6: 10}.get(
        timezone.localdate().month, 1
    )


def _params(source, product_type: str) -> dict:
    spec = PRODUCT_TYPES[product_type]
    params = {
        "month": str(_current_month()),
        "count": str(spec["counts"][0]),
        "week_start": "1",
        "week_end": str(LAST_WEEK),
        "scope": str(TERM_END_WEEK),
        "difficulty": "high",
        "report_mode": "individual",
        "total": "60",
        "duration": str(DEFAULT_DURATION_MINUTES),
        "school_name": "",
        "title": "",
        "allow_reuse": "",
    }
    for key in _FIELDS:
        if key in source:
            params[key] = source.get(key, "")
    return params


def _preview_context(grade: int, product_type: str, params: dict) -> dict:
    try:
        plan = build_plan(grade, product_type, params)
    except PackageError as exc:
        return {"preview": None, "error": str(exc)}
    return {
        "preview": preview_plan(plan),
        "error": "",
        "tree": calendar_tree(grade, plan["week_start"], plan["week_end"]),
        "tree_scope": week_label(plan["week_start"], plan["week_end"]),
    }


def _grade_ctx(grade: int) -> dict:
    return {"ilkokul_grade": grade, "sinif_qs": "?sinif=3" if grade == 3 else ""}


@login_required
@staff_required
def panel_print_exam_package_new(request: HttpRequest) -> HttpResponse:
    source = request.POST if request.method == "POST" else request.GET
    raw_grade = (source.get("sinif") or "").strip()
    grade = int(raw_grade) if raw_grade in {str(g) for g in CALENDAR_GRADES} else 0
    product_type = (source.get("tur") or "").strip()
    if product_type not in PRODUCT_TYPES:
        product_type = ""

    ctx = {"page_title": "Paket oluştur", **_grade_ctx(grade or 4), "grade": grade}
    if not grade:
        ctx.update(
            step=1,
            grade_cards=[
                {"grade": g, "subjects": [s["name"] for s in calendar_tree(g)],
                 "total": sum(s["total"] for s in calendar_tree(g))}
                for g in CALENDAR_GRADES
            ],
        )
        return render(request, "panel/print_exam_package_wizard.html", ctx)
    if not product_type:
        ctx.update(step=2, products=product_cards(), tree=calendar_tree(grade))
        return render(request, "panel/print_exam_package_wizard.html", ctx)

    params = _params(source, product_type)
    if request.method == "POST":
        try:
            group = create_package(build_plan(grade, product_type, params))
        except PackageError:
            pass
        else:
            messages.success(request, "Paket taslak olarak oluşturuldu.")
            return redirect("panel_print_exam_package", group=group)

    ctx.update(_preview_context(grade, product_type, params))
    if request.GET.get("onizleme") == "1":
        return render(request, "panel/partials/print_exam_package_preview.html", ctx)
    ctx.update(
        step=3,
        product_type=product_type,
        product=PRODUCT_TYPES[product_type],
        params=params,
        months=academic_months(),
        difficulties=profile_choices(),
        reports=list(REPORT_LABELS.items()),
        totals=total_choices(),
        max_questions=MAX_QUESTIONS,
    )
    return render(request, "panel/print_exam_package_wizard.html", ctx)


@login_required
@staff_required
def panel_print_exam_package(request: HttpRequest, group: str) -> HttpResponse:
    rows = [exam_package_info(exam) for exam in group_exams(group)]
    if not rows:
        raise Http404("Paket bulunamadı.")
    first = rows[0]
    return render(
        request,
        "panel/print_exam_package.html",
        {
            "page_title": f"Paket {group}",
            "group": group,
            "first": first,
            "rows": rows,
            "missing": sum(r["missing"] for r in rows),
            **_grade_ctx(3 if first["exam"].grade == 3 else 4),
        },
    )
