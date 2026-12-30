"""Paket önizlemesi ve fasiküllerin PrintExam olarak oluşturulması."""

from __future__ import annotations

from django.db import transaction

from content.models import PrintExam, PrintExamItem

from .assemble import replace_questions_preserving_key, subject_cards, subject_targets
from .bank import ensure_grade_curriculum, ilkokul_questions
from .booklet import new_print_exam_token
from .curriculum_weeks import week_label
from .difficulty import mix_report, mix_report_for_exam
from .mix_profiles import profile_label
from .package_fill import pick_subject
from .package_types import PRODUCT_TYPES, REPORT_LABELS, ROLE_LABELS, scope_text
from .print_options import DEFAULT_PRINT_OPTIONS
from .week_lock import PACKAGE_KEY, package_of


def _packages():
    for exam in PrintExam.objects.order_by("id").only("id", "print_options"):
        package = package_of(exam)
        if package:
            yield exam, package


def unique_group(base: str) -> str:
    used = {package.get("package_group") for _exam, package in _packages()}
    group, n = base, 1
    while group in used:
        n += 1
        group = f"{base}-{n}"
    return group


def group_exams(group: str) -> list[PrintExam]:
    if not group:
        return []
    ids = [exam.pk for exam, package in _packages() if package.get("package_group") == group]
    exams = list(PrintExam.objects.filter(pk__in=ids))
    return sorted(exams, key=lambda e: (package_of(e).get("index") or 0, e.pk))


def sibling_question_ids(exam) -> set[str]:
    package = package_of(exam) or {}
    ids = [e.pk for e in group_exams(package.get("package_group")) if e.pk != exam.pk]
    return set(
        PrintExamItem.objects.filter(exam_id__in=ids).values_list("question__public_id", flat=True)
    )


def _metadata(plan: dict, booklet: dict, group: str) -> dict:
    return {
        "exam_code": f"{group}-{booklet['suffix']}",
        "package_group": group,
        "product_type": plan["product_type"],
        "month_name": plan["month_name"],
        "index": booklet["index"],
        "week_limit_start": booklet["week_limit_start"],
        "week_limit_end": booklet["week_limit_end"],
        "exam_role": booklet["exam_role"],
        "new_week_start": booklet["new_week_start"],
        "new_share": booklet["new_share"],
        "report_mode": plan["report_mode"],
        "total_questions": plan["total_questions"],
        "difficulty_profile": plan["difficulty_profile"],
        "allow_reuse": plan["allow_reuse"],
    }


def _labels(package: dict) -> dict:
    spec = PRODUCT_TYPES.get(package.get("product_type"), {})
    return {
        "product_name": spec.get("name", package.get("product_type", "")),
        "role_label": ROLE_LABELS.get(package.get("exam_role"), ""),
        "report_label": REPORT_LABELS.get(package.get("report_mode"), ""),
        "difficulty_label": profile_label(package.get("difficulty_profile")),
        "weeks": week_label(package["week_limit_start"], package["week_limit_end"]),
        "scope": scope_text(package),
    }


def preview_plan(plan: dict) -> dict:
    """Kaydetmeden her fasikülün sorularını ve ders bazında eksiği hesaplar."""
    group = unique_group(plan["group"])
    pools: dict[str, list] = {}
    from .exam_guard import ANSWERED

    for q in ilkokul_questions(plan["grade"]).filter(is_published=True, **ANSWERED).order_by("id"):
        pools.setdefault(q.topic.subject.slug, []).append(q)
    used: set[str] = set()
    rows = []
    for booklet in plan["booklets"]:
        meta = _metadata(plan, booklet, group)
        subjects, picked_all = [], []
        for slug, name, _default in subject_targets(plan["grade"]):
            target = plan["subject_counts"].get(slug, 0)
            pool = pools.get(slug, [])
            avoid: set[str] = set()
            if plan["allow_reuse"]:
                avoid = used
            else:
                pool = [q for q in pool if q.public_id not in used]
            picked = pick_subject(meta, pool, target, avoid=avoid, seed=f"{meta['exam_code']}:{slug}")
            picked_all.extend(picked)
            subjects.append(
                {"name": name, "target": target, "count": len(picked), "missing": target - len(picked)}
            )
        used.update(q.public_id for q in picked_all)
        report = mix_report(picked_all, plan["difficulty_profile"])
        rows.append(
            {
                "title": booklet["title"],
                "meta": meta,
                **_labels(meta),
                "subjects": subjects,
                "shortages": [s for s in subjects if s["missing"]],
                "count": len(picked_all),
                "missing": plan["total_questions"] - len(picked_all),
                "mix_bad": [s["name"] for s in report["subjects"] if not s["ok"]],
                "ids": [q.public_id for q in picked_all],
            }
        )
    return {
        **plan,
        "group": group,
        "rows": rows,
        "missing": sum(r["missing"] for r in rows),
        "report_label": REPORT_LABELS[plan["report_mode"]],
        "difficulty_label": profile_label(plan["difficulty_profile"]),
    }


@transaction.atomic
def create_package(plan: dict) -> str:
    ensure_grade_curriculum(plan["grade"])
    preview = preview_plan(plan)
    order = [slug for slug, _n, _t in subject_targets(plan["grade"])]
    created = []
    for row in preview["rows"]:
        exam = PrintExam.objects.create(
            public_token=new_print_exam_token(),
            title=row["title"],
            school_name=plan["school_name"],
            grade=plan["grade"],
            duration_minutes=plan["duration_minutes"],
            print_options={
                **DEFAULT_PRINT_OPTIONS,
                "make_ab_booklets": plan["make_ab_booklets"],
                "subject_order": order,
                "included_subjects": order,
                "subject_counts": dict(plan["subject_counts"]),
                "exclude_exam_ids": [],
                PACKAGE_KEY: row["meta"],
            },
        )
        replace_questions_preserving_key(exam, row["ids"])
        created.append(exam)
    if not plan["allow_reuse"] and len(created) > 1:
        for exam in created:
            exam.print_options["exclude_exam_ids"] = [e.pk for e in created if e.pk != exam.pk]
            exam.save(update_fields=["print_options", "updated_at"])
    return preview["group"]


def exam_package_info(exam) -> dict | None:
    package = package_of(exam)
    if not package:
        return None
    subjects = [
        {"name": c["name"], "target": c["target"], "count": c["selected_count"], "missing": c["missing"]}
        for c in subject_cards(exam)
        if c["included"]
    ]
    report = mix_report_for_exam(exam)
    return {
        "exam": exam,
        "meta": package,
        **_labels(package),
        "subjects": subjects,
        "shortages": [s for s in subjects if s["missing"]],
        "count": sum(s["count"] for s in subjects),
        "target": sum(s["target"] for s in subjects),
        "missing": sum(s["missing"] for s in subjects),
        "mix_bad": [s["name"] for s in report["subjects"] if not s["ok"]],
    }
