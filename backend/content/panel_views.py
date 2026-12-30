"""Premium rehberli içerik paneli — Ders → Konu → Bilgi/Soru/Test."""

from __future__ import annotations

import math
import re
import types
import uuid

from django.contrib import messages
from content.print_exam.exam_guard import refuse_delete
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Sum
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render, reverse
from django.templatetags.static import static
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods, require_POST

from .models import (
    Announcement,
    AppUser,
    ERROR_REPORT_CATEGORY_CHOICES,
    ERROR_REPORT_STATUS_CHOICES,
    ExamType,
    ExamDistributionTemplate,
    ExamPack,
    MapTemplate,
    OcrIngestLog,
    PromoCode,
    Question,
    QuestionErrorReport,
    QuestionScenario,
    Subject,
    Topic,
    TopicLesson,
    TopicSummaryCard,
    TopicTest,
    get_mobile_ui_config,
    normalize_promo_code,
)
from .map_catalog import MAP_CATALOG, iter_map_entries, map_template_choices
from .map_question_renderer import render_map_question, validate_map_markers
from .ocr import ocr_question_image, strip_option_emphasis
from .ocr_gemini import gemini_configured, is_gemini_quota_error, ocr_question_image_gemini
from .ocr_ingest import (
    finalize_ocr_options_for_panel,
    normalize_correct_option,
    _operator_warning_for_fallback,
    _option_is_corrupt,
    _run_ocr,
    _compose_fallback_log_error,
    panel_form_options,
    prepare_question_for_panel,
    question_form_bootstrap,
    maybe_backfill_question_options,
    maybe_auto_repair_question_on_panel_get,
)
from .topic_classifier import classify_topic_from_ocr
from .ocr_diagnostics import compose_error_message, log_ocr_event
from .svg_equality import repair_equality_ticks
from .svg_sanitize import sanitize_figure_svg
from .push import firebase_ready, send_announcement_push
from .question_fingerprint import (
    content_fingerprint,
    duplicate_flash_html,
    duplicate_payload,
    find_duplicate_question,
    image_fingerprint,
    image_phash,
    stem_fingerprint,
)
from .embeddings import refresh_question_embedding
from .osym_cikmis import (
    normalize_osym_cikmis_label,
    osym_cikmis_suggestions,
    record_osym_cikmis_oneri,
)
from .rich_text_panel import normalize_panel_paste_field
from .rich_text_storage import normalize_question_for_storage
from .panel_context import (
    mark_question_error_reports_reviewed,
    pending_error_report_count,
    pending_telegram_question_count,
    pending_telegram_questions_qs,
    telegram_solution_hold_question_ids,
)
from .telegram_panel import build_pending_telegram_rows
from .test_grouping import (
    assign_question_to_test,
    rebalance_topic_tests,
    tests_for_dropdown,
)

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)


def _pid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _detect_formula_missing(stem: str, options: dict[str, str], raw_text: str) -> bool:
    text = f"{stem}\n" + "\n".join((options or {}).values())
    raw = raw_text or ""
    raw_has_math = bool(
        re.search(r"[=^√]|\\frac|\\sqrt|\d+\s*/\s*\d+|\d+\s*-\s*\d+\s*/\s*\d+", raw)
    )
    has_latex = "$" in text or r"\frac" in text or r"\sqrt" in text
    return raw_has_math and not has_latex


def _detect_char_drift(stem: str, options: dict[str, str], raw_text: str) -> bool:
    text = f"{stem}\n{raw_text}\n" + "\n".join((options or {}).values())
    if "�" in text:
        return True
    # OCR kaynaklı bozulma sinyalleri: çoklu ? ve anlamsız symbol zincirleri.
    return bool(re.search(r"\?{2,}|[<>]{2,}|[|/\\-]{4,}", text))


def _log_ocr_ingest(
    request: HttpRequest,
    *,
    topic: Topic | None = None,
    image_path: str = "",
    source_image_hash: str = "",
    source_image_phash: str = "",
    result=None,
    duplicate_question: Question | None = None,
    duplicate_match: str = "",
    error_message: str = "",
    status: str | None = None,
    raw_response: str = "",
    gemini_error: str = "",
) -> None:
    try:
        stem = (getattr(result, "stem", "") or "") if result is not None else ""
        options = (getattr(result, "options", {}) or {}) if result is not None else {}
        raw_text = (getattr(result, "raw_text", "") or "") if result is not None else ""
        ok = bool(getattr(result, "ok", False)) if result is not None else False
        engine = (getattr(result, "engine", "") or "") if result is not None else ""
        used_model = ""
        if engine.startswith("gemini:"):
            used_model = engine.split(":", 1)[1]
            engine = "gemini"
        elif engine:
            used_model = engine
        computed_status = status or (
            OcrIngestLog.STATUS_SUCCESS if ok else OcrIngestLog.STATUS_FAILED
        )
        err = compose_error_message(
            (getattr(result, "diagnostics", None) if result is not None else None),
            error_message
            or _compose_fallback_log_error(gemini_error, result)
            or (getattr(result, "error", "") or ""),
        )
        diagnostics = getattr(result, "diagnostics", None) if result is not None else {}
        if not isinstance(diagnostics, dict):
            diagnostics = {}
        OcrIngestLog.objects.create(
            image_path=image_path or "",
            source_image_hash=source_image_hash or "",
            source_image_phash=source_image_phash or "",
            engine=engine,
            used_model=used_model,
            status=computed_status,
            topic=topic,
            duplicate_question=duplicate_question,
            duplicate_match=duplicate_match or "",
            initiated_by=request.user if request.user.is_authenticated else None,
            ok=ok,
            error_message=err,
            raw_response=raw_response or raw_text,
            stem=stem,
            options=options if isinstance(options, dict) else {},
            raw_text=raw_text,
            issue_formula_missing=_detect_formula_missing(stem, options, raw_text),
            issue_char_drift=_detect_char_drift(stem, options, raw_text),
            diagnostics=diagnostics,
        )
        log_ocr_event(
            diagnostics=diagnostics,
            image_path=image_path,
            ok=ok,
            status=computed_status,
        )
    except Exception:
        # OCR logu ana akışı bozmamalı.
        return


def _store_ocr_draft(
    request: HttpRequest,
    *,
    topic_id: int,
    stem: str,
    options: dict[str, str],
    figure_svg: str = "",
    solution: str = "",
    correct_option: str = "",
    source_image_hash: str = "",
    source_image_phash: str = "",
    test_assignment: str = "auto",
) -> None:
    request.session["ocr_draft"] = {
        "topic_id": topic_id,
        "stem": stem,
        "option_a": options.get("A", ""),
        "option_b": options.get("B", ""),
        "option_c": options.get("C", ""),
        "option_d": options.get("D", ""),
        "option_e": options.get("E", ""),
        "figure_svg": figure_svg,
        "solution": solution,
        "correct_option": correct_option,
        "source_image_hash": source_image_hash,
        "source_image_phash": source_image_phash,
        "test_assignment": test_assignment,
    }
    request.session.modified = True


def _pop_ocr_draft(request: HttpRequest, topic_id: int) -> dict | None:
    draft = request.session.pop("ocr_draft", None)
    if isinstance(draft, dict) and draft.get("topic_id") == topic_id:
        return draft
    return None


def _store_manual_prefs(
    request: HttpRequest,
    *,
    topic_id: int,
    test_assignment: str = "auto",
) -> None:
    request.session["manual_question_prefs"] = {
        "topic_id": topic_id,
        "test_assignment": test_assignment,
    }
    request.session.modified = True


def _pop_manual_prefs(request: HttpRequest, topic_id: int) -> dict | None:
    prefs = request.session.pop("manual_question_prefs", None)
    if isinstance(prefs, dict) and prefs.get("topic_id") == topic_id:
        return prefs
    return None


def _question_picker_state(request: HttpRequest) -> dict:
    """Ders/konu seçimi — hızlı OCR ve manuel soru formları."""
    subjects = Subject.objects.filter(is_active=True).kpss_bank().order_by(
        "sort_order", "name"
    )
    selected_subject_id = request.POST.get("subject_id") or request.GET.get(
        "subject_id"
    )
    selected_topic_id = request.POST.get("topic_id") or request.GET.get(
        "topic_id"
    )
    if selected_topic_id and str(selected_topic_id).isdigit():
        topic = (
            Topic.objects.filter(pk=int(selected_topic_id), is_active=True)
            .select_related("subject")
            .first()
        )
        if topic:
            selected_subject_id = str(topic.subject_id)
    topics = Topic.objects.none()
    if selected_subject_id and str(selected_subject_id).isdigit():
        topics = Topic.objects.filter(
            subject_id=int(selected_subject_id), is_active=True
        ).order_by("sort_order", "name")
    test_dd = None
    if selected_topic_id and str(selected_topic_id).isdigit():
        t = Topic.objects.filter(pk=int(selected_topic_id)).first()
        if t:
            test_dd = tests_for_dropdown(t)
    return {
        "subjects": subjects,
        "topics": topics,
        "selected_subject_id": int(selected_subject_id)
        if selected_subject_id and str(selected_subject_id).isdigit()
        else None,
        "selected_topic_id": int(selected_topic_id)
        if selected_topic_id and str(selected_topic_id).isdigit()
        else None,
        "selected_assignment": request.POST.get("test_assignment", "auto"),
        "test_dd": test_dd,
    }


def _question_from_draft(draft: dict) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        pk=None,
        stem=draft.get("stem", ""),
        subtopic="",
        option_a=draft.get("option_a", ""),
        option_b=draft.get("option_b", ""),
        option_c=draft.get("option_c", ""),
        option_d=draft.get("option_d", ""),
        option_e=draft.get("option_e", ""),
        options_are_images=bool(draft.get("options_are_images")),
        option_a_image=None,
        option_b_image=None,
        option_c_image=None,
        option_d_image=None,
        option_e_image=None,
        correct_option=normalize_correct_option(draft.get("correct_option", "")),
        solution=draft.get("solution", ""),
        figure_svg=draft.get("figure_svg", ""),
        source_image_hash=draft.get("source_image_hash", ""),
        source_image_phash=draft.get("source_image_phash", ""),
        is_published=True,
        osym_sordu=False,
        map_template="",
        map_markers=[],
        image=None,
    )


def _apply_option_images_from_request(question: Question, request: HttpRequest) -> None:
    """Görsel şık checkbox + A–E ImageField yükleme / temizleme."""
    from .option_image_crop import VISUAL_OPTION_PLACEHOLDER, data_url_to_bytes

    visual = request.POST.get("options_are_images") == "on"
    question.options_are_images = visual
    for letter in "ABCDE":
        key = letter.lower()
        field_name = f"option_{key}_image"
        clear = request.POST.get(f"clear_{field_name}") == "on"
        uploaded = request.FILES.get(field_name)
        data_url = (request.POST.get(f"{field_name}_data") or "").strip()
        current = getattr(question, field_name)
        if clear:
            if current:
                try:
                    current.delete(save=False)
                except Exception:  # noqa: BLE001
                    pass
            setattr(question, field_name, None)
            continue
        payload = None
        filename = ""
        if uploaded:
            payload = uploaded
            filename = f"opt_{letter}_{question.public_id}_{uploaded.name}"
        else:
            raw = data_url_to_bytes(data_url) if data_url else None
            if raw:
                payload = ContentFile(raw)
                filename = f"opt_{letter}_{question.public_id}.png"
        if payload is None:
            continue
        if current:
            try:
                current.delete(save=False)
            except Exception:  # noqa: BLE001
                pass
        getattr(question, field_name).save(filename, payload, save=False)
    if visual:
        for attr in ("option_a", "option_b", "option_c", "option_d", "option_e"):
            if not (getattr(question, attr) or "").strip():
                setattr(question, attr, VISUAL_OPTION_PLACEHOLDER)
    else:
        for letter in "ABCDE":
            field_name = f"option_{letter.lower()}_image"
            current = getattr(question, field_name)
            if current and request.POST.get(f"clear_{field_name}") != "on":
                # Görsel mod kapalıysa mevcut crop'ları silmeyiz; yalnızca bayrak kapanır.
                pass


def _discard_question_image(question: Question) -> None:
    """Soru görselini diskten sil — OCR / Telegram tarama fotoğrafı kalmasın."""
    if not question.image:
        return
    try:
        question.image.delete(save=False)
    except Exception:  # noqa: BLE001 — dosya yoksa yine alanı temizle
        pass
    question.image = None


def _discard_solution_image(question: Question) -> None:
    """Çözüm görselini diskten sil."""
    if not question.solution_image:
        return
    try:
        question.solution_image.delete(save=False)
    except Exception:  # noqa: BLE001
        pass
    question.solution_image = None


def _is_geometry_solution_overlay(question: Question) -> bool:
    """OCR/Gemini `solution_overlay_*` annotasyon PNG'si mi?"""
    name = (getattr(question.solution_image, "name", None) or "").replace(
        "\\", "/"
    )
    return "solution_overlay_" in name.split("/")[-1]


def _discard_stale_geometry_solution_overlay(
    question: Question, *, figure_svg: str
) -> None:
    """Vektör şekil varken eski annotasyon PNG soru/çözüm şeklini bozar — sil."""
    if not (figure_svg or "").strip():
        return
    if not question.solution_image:
        return
    if not _is_geometry_solution_overlay(question):
        return
    _discard_solution_image(question)


def _sanitize_figure_svg(raw: str) -> str:
    return sanitize_figure_svg(raw)


def _lookup_question_by_query(raw: str) -> Question | None:
    """Panel araması: sayısal pk veya public_id (örn. q_f0f5fc7ff9)."""
    q = (raw or "").strip().lstrip("#")
    if not q:
        return None
    base = Question.objects.select_related("topic")
    if q.isdigit():
        found = base.filter(pk=int(q)).first()
        if found:
            return found
    found = base.filter(public_id__iexact=q).first()
    if found:
        return found
    if not q.lower().startswith("q_"):
        return base.filter(public_id__iexact=f"q_{q}").first()
    return None


@login_required
@staff_required
def panel_home(request: HttpRequest) -> HttpResponse:
    question_query = (request.GET.get("q") or "").strip()
    if question_query:
        question = _lookup_question_by_query(question_query)
        if question:
            return redirect(
                "panel_question_edit",
                topic_id=question.topic_id,
                question_id=question.pk,
            )
        messages.error(
            request,
            f"«{question_query}» ile eşleşen soru bulunamadı.",
        )

    # Yalnızca aktif müfredat dersleri — test/probe (dbg_cap, fp_d_probe)
    # artıkları is_active olsa bile burada listelenmemeli; boş junk silinir.
    subjects = (
        Subject.objects.filter(is_active=True)
        .kpss_bank()
        .exclude(slug__startswith="dbg_")
        .exclude(slug__endswith="_probe")
        .exclude(slug__in=("fp_d", "dbg_cap"))
        .annotate(
            topic_count=Count("topics", distinct=True),
            question_count=Count("topics__questions", distinct=True),
        )
        .order_by("sort_order", "name")
    )
    today_start = timezone.localtime().replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    hold_ids = telegram_solution_hold_question_ids()
    today_qs = Question.objects.filter(
        created_at__gte=today_start,
        topic__subject__content_bank=Subject.BANK_KPSS,
    )
    if hold_ids:
        today_qs = today_qs.exclude(pk__in=hold_ids)
    today_questions = list(
        today_qs.select_related("topic", "topic__subject").order_by("-created_at")[:100]
    )
    today_pending_count = sum(
        1
        for q in today_questions
        if (
            not q.is_published
            and q.submission_source == Question.SUBMISSION_SOURCE_TELEGRAM
        )
    )
    return render(
        request,
        "panel/subjects.html",
        {
            "subjects": subjects,
            "today_questions": today_questions,
            "today_question_count": today_qs.count(),
            "today_pending_count": today_pending_count,
            "question_query": question_query,
            "page_title": "Dersler",
        },
    )


def _map_templates_for_editor() -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for map_id, entry in iter_map_entries():
        if entry.get("source") == "media":
            item = {
                "kind": entry["kind"],
                "title": entry["title"],
                "asset": entry.get("url") or "",
            }
            editor_url = entry.get("editor_url") or entry.get("url") or ""
            if editor_url:
                item["editor_asset"] = editor_url
        else:
            item = {
                "kind": entry["kind"],
                "title": entry["title"],
                "asset": static(entry["asset"]),
            }
            editor_asset = entry.get("editor_asset")
            if editor_asset:
                item["editor_asset"] = static(editor_asset)
        if entry.get("paint"):
            item["paint"] = True
        result[map_id] = item
    return result


def _maps_list_context() -> list[dict]:
    maps: list[dict] = []
    for map_id, entry in iter_map_entries():
        builtin = bool(entry.get("builtin"))
        if entry.get("source") == "media":
            preview = entry.get("url") or ""
            preview_is_static = False
        else:
            preview = entry["asset"]
            preview_is_static = True
        maps.append(
            {
                "id": map_id,
                "title": entry["title"],
                "kind": entry["kind"],
                "description": entry.get("description", ""),
                "preview": preview,
                "preview_is_static": preview_is_static,
                "can_delete": not builtin,
                "builtin": builtin,
            }
        )
    return maps


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_maps(request: HttpRequest) -> HttpResponse:
    """Harita şablonlarını listele; POST ile yeni harita ekle."""
    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()
        kind = (request.POST.get("kind") or MapTemplate.KIND_STATIC).strip()
        description = (request.POST.get("description") or "").strip()
        image = request.FILES.get("image")
        editor_image = request.FILES.get("editor_image")

        if kind not in {MapTemplate.KIND_MARKER, MapTemplate.KIND_STATIC}:
            messages.error(request, "Geçersiz harita türü.")
            return redirect("panel_maps")
        if not title:
            messages.error(request, "Başlık gerekli.")
            return redirect("panel_maps")
        if not image:
            messages.error(request, "Harita görseli gerekli.")
            return redirect("panel_maps")

        slug = slugify(title)
        if not slug:
            slug = f"harita-{uuid.uuid4().hex[:8]}"
        if slug in MAP_CATALOG or MapTemplate.objects.filter(slug=slug).exists():
            messages.error(request, f"“{slug}” kodu zaten kullanılıyor. Başlığı değiştirin.")
            return redirect("panel_maps")
        MapTemplate.objects.create(
            slug=slug,
            title=title,
            kind=kind,
            description=description[:255],
            image=image,
            editor_image=editor_image if editor_image else None,
        )
        messages.success(request, f"“{title}” haritası eklendi.")
        return redirect("panel_maps")

    return render(
        request,
        "panel/maps.html",
        {
            "maps": _maps_list_context(),
            "page_title": "Haritalar",
            "kind_choices": MapTemplate.KIND_CHOICES,
        },
    )


@login_required
@staff_required
@require_POST
def panel_map_delete(request: HttpRequest, slug: str) -> HttpResponse:
    """Özel harita şablonunu sil (sistem haritaları silinmez)."""
    if slug in MAP_CATALOG:
        messages.error(request, "Sistem haritaları silinemez.")
        return redirect("panel_maps")

    tmpl = get_object_or_404(MapTemplate, slug=slug)
    in_use = Question.objects.filter(map_template=slug).count()
    if in_use:
        messages.error(
            request,
            f"“{tmpl.title}” {in_use} soruda kullanılıyor; önce sorulardan kaldırın.",
        )
        return redirect("panel_maps")

    title = tmpl.title
    tmpl.image.delete(save=False)
    if tmpl.editor_image:
        tmpl.editor_image.delete(save=False)
    tmpl.delete()
    messages.success(request, f"“{title}” silindi.")
    return redirect("panel_maps")


def _quality_number(
    raw: str | None,
    *,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    try:
        value = float(raw) if raw not in (None, "") else default
    except (TypeError, ValueError):
        return default
    if not math.isfinite(value):
        return default
    return min(max(value, minimum), maximum)


def _quality_id(raw: str | None) -> int | None:
    value = (raw or "").strip()
    if not value.isdigit():
        return None
    parsed = int(value)
    return parsed if parsed <= 9_223_372_036_854_775_807 else None


@login_required
@staff_required
def panel_quality(request: HttpRequest) -> HttpResponse:
    """Ders/konu bazında düşük puanlı soruları inceleme ekranı."""

    min_votes = int(
        _quality_number(
            request.GET.get("min_votes"),
            default=10,
            minimum=1,
            maximum=10000,
        )
    )
    max_rating = _quality_number(
        request.GET.get("max_rating"),
        default=2.5,
        minimum=1,
        maximum=5,
    )
    subject_raw = request.GET.get("subject", "")
    topic_raw = request.GET.get("topic", "")
    subject_id = _quality_id(subject_raw)
    topic_id = _quality_id(topic_raw)

    annotated_questions = Question.objects.filter(
        is_published=True,
    ).select_related(
        "topic",
        "topic__subject",
    ).annotate(
        rating_average=Avg("ratings__stars"),
        rating_count=Count("ratings"),
        rating_sum=Sum("ratings__stars"),
    )

    summary_subjects = Subject.objects.order_by("sort_order", "name")
    summary_questions = Question.objects.filter(
        is_published=True,
    ).values(
        "id",
        "topic__subject_id",
    ).annotate(
        rating_count=Count("ratings"),
        rating_sum=Sum("ratings__stars"),
    )
    if subject_id is not None:
        summary_subjects = summary_subjects.filter(pk=subject_id)
        summary_questions = summary_questions.filter(topic__subject_id=subject_id)
    if topic_id is not None:
        summary_subjects = summary_subjects.filter(topics__id=topic_id).distinct()
        summary_questions = summary_questions.filter(topic_id=topic_id)

    summary_rows: dict[int, dict] = {}
    for subject in summary_subjects:
        summary_rows[subject.id] = {
            "subject": subject,
            "rating_sum": 0,
            "total_votes": 0,
            "eligible_questions": 0,
            "low_questions": 0,
        }
    for question in summary_questions:
        row = summary_rows.get(question["topic__subject_id"])
        if row is None:
            continue
        count = int(question["rating_count"] or 0)
        rating_sum = int(question["rating_sum"] or 0)
        row["rating_sum"] += rating_sum
        row["total_votes"] += count
        if count >= min_votes:
            row["eligible_questions"] += 1
            if count and rating_sum / count <= max_rating:
                row["low_questions"] += 1

    subject_summaries = []
    for row in summary_rows.values():
        votes = row["total_votes"]
        row["average_rating"] = (
            row["rating_sum"] / votes if votes else None
        )
        subject_summaries.append(row)
    subject_summaries.sort(
        key=lambda row: (
            row["average_rating"] is None,
            row["average_rating"] or 0,
            row["subject"].sort_order,
        )
    )

    low_questions = annotated_questions.filter(
        rating_count__gte=min_votes,
        rating_average__lte=max_rating,
    )
    if subject_id is not None:
        low_questions = low_questions.filter(topic__subject_id=subject_id)
    if topic_id is not None:
        low_questions = low_questions.filter(topic_id=topic_id)
    low_questions = low_questions.order_by(
        "rating_average",
        "-rating_count",
        "public_id",
    )
    paginator = Paginator(low_questions, 50)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_query = request.GET.copy()
    page_query.pop("page", None)

    topics = Topic.objects.select_related("subject").order_by(
        "subject__sort_order",
        "sort_order",
        "name",
    )
    if subject_id is not None:
        topics = topics.filter(subject_id=subject_id)

    return render(
        request,
        "panel/quality_dashboard.html",
        {
            "page_title": "Soru kalitesi",
            "subjects": Subject.objects.order_by("sort_order", "name"),
            "topics": topics,
            "subject_summaries": subject_summaries,
            "low_questions": page_obj,
            "low_question_count": paginator.count,
            "page_query": page_query.urlencode(),
            "selected_subject_id": subject_id,
            "selected_topic_id": topic_id,
            "min_votes": min_votes,
            "max_rating": max_rating,
        },
    )


@login_required
@staff_required
def panel_error_reports(request: HttpRequest) -> HttpResponse:
    """Öğrenci hata bildirimleri — incelenecek sorular havuzu."""
    status = (request.GET.get("status") or "open").strip()
    category = (request.GET.get("category") or "").strip()
    subject_id = _quality_id(request.GET.get("subject"))
    topic_id = _quality_id(request.GET.get("topic"))

    qs = QuestionErrorReport.objects.select_related(
        "question",
        "question__topic",
        "question__topic__subject",
        "user",
    )
    if status and status != "all":
        qs = qs.filter(status=status)
    if category:
        qs = qs.filter(category=category)
    if subject_id is not None:
        qs = qs.filter(question__topic__subject_id=subject_id)
    if topic_id is not None:
        qs = qs.filter(question__topic_id=topic_id)

    qs = qs.order_by("-created_at")
    paginator = Paginator(qs, 40)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_query = request.GET.copy()
    page_query.pop("page", None)

    topics = Topic.objects.select_related("subject").order_by(
        "subject__sort_order",
        "sort_order",
        "name",
    )
    if subject_id is not None:
        topics = topics.filter(subject_id=subject_id)

    status_counts = {
        row["status"]: row["count"]
        for row in QuestionErrorReport.objects.values("status").annotate(
            count=Count("id")
        )
    }

    return render(
        request,
        "panel/error_reports.html",
        {
            "page_title": "İncelenecek sorular",
            "reports": page_obj,
            "report_count": paginator.count,
            "page_query": page_query.urlencode(),
            "subjects": Subject.objects.order_by("sort_order", "name"),
            "topics": topics,
            "selected_subject_id": subject_id,
            "selected_topic_id": topic_id,
            "selected_status": status,
            "selected_category": category,
            "status_choices": ERROR_REPORT_STATUS_CHOICES,
            "category_choices": ERROR_REPORT_CATEGORY_CHOICES,
            "status_counts": status_counts,
            "open_count": pending_error_report_count(),
        },
    )


@login_required
@staff_required
@require_POST
def panel_error_report_status(
    request: HttpRequest, report_id: int
) -> HttpResponse:
    report = get_object_or_404(QuestionErrorReport, pk=report_id)
    new_status = (request.POST.get("status") or "").strip()
    valid = {c[0] for c in ERROR_REPORT_STATUS_CHOICES}
    if new_status not in valid:
        return HttpResponseBadRequest("Geçersiz durum.")
    report.status = new_status
    report.save(update_fields=["status", "updated_at"])
    messages.success(
        request,
        f"{report.question.public_id} bildirimi → "
        f"{report.get_status_display()}.",
    )
    next_url = request.POST.get("next") or reverse("panel_error_reports")
    return redirect(next_url)


@login_required
@staff_required
def panel_pending_questions(request: HttpRequest) -> HttpResponse:
    """Telegram (ve benzeri) kaynaklı onay bekleyen sorular."""
    filter_key = (request.GET.get("filter") or "all").strip().lower()
    if filter_key not in {"all", "risky", "ok"}:
        filter_key = "all"

    base_qs = pending_telegram_questions_qs().select_related(
        "topic", "topic__subject"
    )
    all_rows = build_pending_telegram_rows(base_qs, filter_key="all")
    risky_count = sum(1 for row in all_rows if row.flags.is_risky)
    if filter_key == "risky":
        rows = [row for row in all_rows if row.flags.is_risky]
    elif filter_key == "ok":
        rows = [row for row in all_rows if not row.flags.is_risky]
    else:
        rows = all_rows

    paginator = Paginator(rows, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    page_query = request.GET.copy()
    page_query.pop("page", None)

    return render(
        request,
        "panel/pending_questions.html",
        {
            "page_title": "Onay bekleyen sorular",
            "rows": page_obj,
            "question_count": paginator.count,
            "risky_count": risky_count,
            "filter_key": filter_key,
            "page_query": page_query.urlencode(),
            "pending_count": pending_telegram_question_count(),
        },
    )


@login_required
@staff_required
@require_POST
def panel_pending_question_reject(
    request: HttpRequest, question_id: int
) -> HttpResponse:
    question = get_object_or_404(
        Question,
        pk=question_id,
        submission_source=Question.SUBMISSION_SOURCE_TELEGRAM,
        is_published=False,
    )
    if refuse_delete(request, [question]):
        return redirect("panel_pending_questions")
    public_id = question.public_id
    # Model.delete görseli de siler; önce açıkça boşalt (orphan media olmasın).
    _discard_question_image(question)
    question.delete()
    messages.success(
        request,
        f"{public_id} reddedildi; kayıt ve kaynak görsel sunucudan silindi.",
    )
    next_url = request.POST.get("next") or reverse("panel_pending_questions")
    return redirect(next_url)


@login_required
@staff_required
def panel_topic_options(request: HttpRequest, subject_id: int) -> HttpResponse:
    """HTMX: derse göre konu <option> listesi."""
    subject = get_object_or_404(Subject, pk=subject_id)
    topics = subject.topics.filter(is_active=True).order_by(
        "sort_order", "name"
    )
    selected_raw = request.GET.get("selected") or ""
    selected_topic_id = (
        int(selected_raw) if selected_raw.isdigit() else None
    )
    return render(
        request,
        "panel/partials/topic_options.html",
        {
            "topics": topics,
            "selected_topic_id": selected_topic_id,
        },
    )


@login_required
@staff_required
def panel_test_options(request: HttpRequest, topic_id: int) -> HttpResponse:
    """Konuya göre test atama <option> listesi."""
    topic = get_object_or_404(Topic, pk=topic_id)
    selected = request.GET.get("selected")
    selected_id = int(selected) if selected and selected.isdigit() else None
    ctx = tests_for_dropdown(topic, selected_test_id=selected_id)
    return render(request, "panel/partials/test_options.html", ctx)


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_quick_question(request: HttpRequest) -> HttpResponse:
    """Görsel yükle → ders/konu seç → onayla → soru taslağı oluştur."""
    picker = _question_picker_state(request)
    subjects = picker["subjects"]
    topics = picker["topics"]
    selected_subject_id = picker["selected_subject_id"]
    selected_topic_id = picker["selected_topic_id"]
    test_dd = picker["test_dd"]

    error = ""
    duplicate = None
    force_duplicate = request.POST.get("force_duplicate") == "1"
    if request.method == "POST":
        topic_id = request.POST.get("topic_id")
        image = request.FILES.get("image")
        if not image:
            error = "Soru görseli zorunlu."
            messages.error(
                request,
                "Soru görseli yüklenmedi. Lütfen bir görsel seçip tekrar deneyin.",
            )
        elif not topic_id:
            error = "Ders ve konu seçmelisiniz."
            messages.error(request, "Ders ve konu seçmeden OCR yapılamaz.")
        else:
            topic = get_object_or_404(Topic, pk=topic_id, is_active=True)
            try:
                if hasattr(image, "seek"):
                    image.seek(0)
                mime = getattr(image, "content_type", "image/png") or "image/png"
                ocr, img_hash, img_phash, gemini_attempted, gemini_failed, gemini_error = (
                    _run_ocr(image, mime=mime)
                )
            except Exception:  # noqa: BLE001
                _log_ocr_ingest(
                    request,
                    topic=topic,
                    image_path=getattr(image, "name", "") or "",
                    source_image_hash=img_hash if "img_hash" in locals() else "",
                    source_image_phash=img_phash if "img_phash" in locals() else "",
                    error_message="OCR sırasında beklenmeyen hata",
                    status=OcrIngestLog.STATUS_FAILED,
                )
                messages.error(
                    request,
                    "OCR sırasında beklenmeyen bir hata oluştu. "
                    "Görseli kontrol edip tekrar deneyin.",
                )
                error = "OCR başarısız."
            else:
                if hasattr(image, "seek"):
                    image.seek(0)

                hard_fail = (not ocr.ok) and not (
                    (ocr.stem or "").strip() or (ocr.raw_text or "").strip()
                )
                if hard_fail:
                    _log_ocr_ingest(
                        request,
                        topic=topic,
                        image_path=getattr(image, "name", "") or "",
                        source_image_hash=img_hash,
                        source_image_phash=img_phash,
                        result=ocr,
                        status=OcrIngestLog.STATUS_FAILED,
                    )
                    messages.error(
                        request,
                        ocr.error
                        or "Görselden metin okunamadı. "
                        "Tesseract kurulumunu veya görsel kalitesini kontrol edin.",
                    )
                    error = ocr.error or "Görselden metin okunamadı."
                else:
                    stem = (ocr.stem or "").strip()
                    if not stem:
                        stem = "Aşağıdaki görsele göre cevaplayınız."

                    opts = ocr.options
                    option_a = strip_option_emphasis(
                        (opts.get("A") or "").strip()
                    )
                    option_b = strip_option_emphasis(
                        (opts.get("B") or "").strip()
                    )
                    option_c = strip_option_emphasis(
                        (opts.get("C") or "").strip()
                    )
                    option_d = strip_option_emphasis(
                        (opts.get("D") or "").strip()
                    )
                    option_e = strip_option_emphasis(
                        (opts.get("E") or "").strip()
                    )
                    figure_svg = _sanitize_figure_svg(
                        getattr(ocr, "figure_svg", "") or ""
                    )
                    correct_option = normalize_correct_option(
                        getattr(ocr, "correct_option", "")
                    )
                    solution = (getattr(ocr, "solution", "") or "").strip()

                    c_hash = content_fingerprint(
                        stem,
                        option_a,
                        option_b,
                        option_c,
                        option_d,
                        option_e,
                    )
                    s_hash = stem_fingerprint(stem)
                    dup, match = find_duplicate_question(
                        content_hash=c_hash,
                        stem_hash=s_hash,
                        image_hash=img_hash,
                        image_phash_hex=img_phash,
                        require_options=bool(
                            option_a and option_b and option_c
                        ),
                        stem=stem,
                        option_a=option_a,
                        option_b=option_b,
                        option_c=option_c,
                        option_d=option_d,
                        option_e=option_e,
                    )
                    _log_ocr_ingest(
                        request,
                        topic=topic,
                        image_path=getattr(image, "name", "") or "",
                        source_image_hash=img_hash,
                        source_image_phash=img_phash,
                        result=ocr,
                        duplicate_question=dup,
                        duplicate_match=match,
                        status=(
                            OcrIngestLog.STATUS_FALLBACK_SUCCESS
                            if gemini_attempted and gemini_failed and ocr.ok
                            else OcrIngestLog.STATUS_SUCCESS
                        ),
                        gemini_error=gemini_error,
                    )
                    if dup and not force_duplicate:
                        duplicate = duplicate_payload(dup, match)
                        error = (
                            "Bu soruyu daha önce yüklediniz. "
                            "Tüm sorular benzersiz olmalı."
                        )
                        messages.error(
                            request,
                            duplicate_flash_html(
                                duplicate,
                                prefix=error,
                            ),
                            extra_tags="html",
                        )
                    else:
                        _store_ocr_draft(
                            request,
                            topic_id=topic.id,
                            stem=stem,
                            options={
                                "A": option_a,
                                "B": option_b,
                                "C": option_c,
                                "D": option_d,
                                "E": option_e,
                            },
                            figure_svg=figure_svg,
                            solution=solution,
                            correct_option=correct_option,
                            source_image_hash=img_hash,
                            source_image_phash=img_phash,
                            test_assignment=request.POST.get(
                                "test_assignment", "auto"
                            ),
                        )
                        if ocr.ok and any(opts.values()):
                            if gemini_failed and (
                                is_gemini_quota_error(gemini_error)
                                or not (correct_option or "").strip()
                            ):
                                warn = _operator_warning_for_fallback(
                                    gemini_failed=True,
                                    gemini_error=gemini_error or "",
                                    correct_option=correct_option or "",
                                )
                                messages.warning(
                                    request,
                                    warn
                                    or (
                                        "Gemini yedek OCR — doğru cevabı "
                                        "panelden kontrol edin."
                                    ),
                                )
                            else:
                                messages.success(
                                    request,
                                    "Görselden metin okundu — "
                                    "kontrol edip Kaydet'e basın.",
                                )
                        elif ocr.raw_text:
                            messages.warning(
                                request,
                                "Kısmi okuma — alanları düzenleyip "
                                "Kaydet'e basın.",
                            )
                        else:
                            messages.warning(
                                request,
                                "Metin okunamadı — alanları elle doldurup "
                                "Kaydet'e basın.",
                            )
                        return redirect(
                            "panel_question_new", topic_id=topic.id
                        )

    return render(
        request,
        "panel/quick_question.html",
        {
            **picker,
            "error": error,
            "duplicate": duplicate,
            "page_title": "Görselden soru ekle",
        },
    )


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_manual_question(request: HttpRequest) -> HttpResponse:
    """Ders/konu seç → metin ve şıkları elle gir."""
    picker = _question_picker_state(request)
    error = ""

    if request.method == "POST":
        topic_id = request.POST.get("topic_id")
        if not topic_id:
            error = "Ders ve konu seçmelisiniz."
        else:
            topic = get_object_or_404(Topic, pk=topic_id, is_active=True)
            _store_manual_prefs(
                request,
                topic_id=topic.id,
                test_assignment=request.POST.get("test_assignment", "auto"),
            )
            return redirect("panel_question_new", topic_id=topic.id)

    return render(
        request,
        "panel/manual_question.html",
        {
            **picker,
            "error": error,
            "page_title": "Manuel soru ekle",
        },
    )


@login_required
@staff_required
@require_POST
def panel_ocr_question(request: HttpRequest) -> HttpResponse:
    """Görsel yükle → JSON stem + A–E (doğru cevap yok)."""
    image = request.FILES.get("image")
    if not image:
        messages.error(
            request,
            "Soru görseli yüklenmedi. Lütfen bir görsel seçip tekrar deneyin.",
        )
        return JsonResponse(
            {"ok": False, "error": "Görsel gerekli."},
            status=400,
        )

    exclude_raw = request.POST.get("exclude_question_id") or ""
    exclude_pk = int(exclude_raw) if exclude_raw.isdigit() else None
    topic_raw = request.POST.get("topic_id") or ""
    topic = Topic.objects.filter(pk=topic_raw, is_active=True).first() if topic_raw else None

    try:
        if hasattr(image, "seek"):
            image.seek(0)
        mime = getattr(image, "content_type", "image/png") or "image/png"
        result, img_hash, img_phash, gemini_attempted, gemini_failed, gemini_error = (
            _run_ocr(image, mime=mime)
        )
    except Exception:  # noqa: BLE001
        _log_ocr_ingest(
            request,
            topic=topic,
            image_path=getattr(image, "name", "") or "",
            source_image_hash=img_hash if "img_hash" in locals() else "",
            source_image_phash=img_phash if "img_phash" in locals() else "",
            error_message="OCR sırasında beklenmeyen hata",
            status=OcrIngestLog.STATUS_FAILED,
        )
        messages.error(
            request,
            "OCR sırasında beklenmeyen bir hata oluştu. "
            "Görseli kontrol edip tekrar deneyin.",
        )
        return JsonResponse(
            {
                "ok": False,
                "error": "OCR başarısız.",
                "stem": "",
                "options": {k: "" for k in "ABCDE"},
            },
            status=500,
        )

    hard_fail = (not result.ok) and not (
        (result.stem or "").strip() or (result.raw_text or "").strip()
    )
    if hard_fail:
        err = result.error or "Görselden metin okunamadı."
        _log_ocr_ingest(
            request,
            topic=topic,
            image_path=getattr(image, "name", "") or "",
            source_image_hash=img_hash,
            source_image_phash=img_phash,
            result=result,
            status=OcrIngestLog.STATUS_FAILED,
        )
        messages.error(request, err)
        return JsonResponse(
            {
                "ok": False,
                "error": err,
                "stem": "",
                "options": result.options or {k: "" for k in "ABCDE"},
                "raw_text": result.raw_text or "",
                "engine": getattr(result, "engine", "tesseract"),
            },
            status=422,
            json_dumps_params={"ensure_ascii": False},
            charset="utf-8",
        )

    stem_out, opts, options_corrupt = finalize_ocr_options_for_panel(
        result.stem or "",
        result.options or {},
        result.raw_text or "",
    )
    from .ocr_gemini import strip_geometry_auto_solution

    figure_out = _sanitize_figure_svg(getattr(result, "figure_svg", "") or "")
    solution_out = strip_geometry_auto_solution(
        stem_out,
        opts,
        figure_out,
        getattr(result, "solution", "") or "",
    )
    c_hash = content_fingerprint(
        stem_out,
        opts.get("A", ""),
        opts.get("B", ""),
        opts.get("C", ""),
        opts.get("D", ""),
        opts.get("E", ""),
    )
    s_hash = stem_fingerprint(stem_out)
    dup, match = find_duplicate_question(
        content_hash=c_hash,
        stem_hash=s_hash,
        image_hash=img_hash,
        image_phash_hex=img_phash,
        exclude_pk=exclude_pk,
        require_options=bool(
            (opts.get("A") or "").strip()
            and (opts.get("B") or "").strip()
            and (opts.get("C") or "").strip()
        ),
        stem=stem_out,
        option_a=opts.get("A", ""),
        option_b=opts.get("B", ""),
        option_c=opts.get("C", ""),
        option_d=opts.get("D", ""),
        option_e=opts.get("E", ""),
    )
    classified = classify_topic_from_ocr(
        stem_out,
        opts,
        result.raw_text or "",
        topic_slug_hint=getattr(result, "topic_slug", "") or "",
        subject_slug_hint=getattr(result, "subject_slug", "") or "",
        fallback=topic,
    )
    _log_ocr_ingest(
        request,
        topic=topic,
        image_path=getattr(image, "name", "") or "",
        source_image_hash=img_hash,
        source_image_phash=img_phash,
        result=result,
        duplicate_question=dup,
        duplicate_match=match,
        status=(
            OcrIngestLog.STATUS_FALLBACK_SUCCESS
            if gemini_attempted and gemini_failed and result.ok
            else OcrIngestLog.STATUS_SUCCESS
        ),
        gemini_error=gemini_error,
    )
    from .option_image_crop import crops_to_data_urls

    option_crops = getattr(result, "option_image_bytes", None) or {}
    options_visual = bool(getattr(result, "options_visual", False) and option_crops)
    option_data_urls: dict[str, str] = {}
    if options_visual:
        try:
            option_data_urls = crops_to_data_urls(option_crops)
        except Exception:  # noqa: BLE001
            options_visual = False
            option_data_urls = {}
    payload = {
        "ok": result.ok,
        "stem": stem_out,
        "options": opts,
        "options_corrupt": options_corrupt,
        "soru_metni": stem_out,
        "siklar": opts,
        "sekil_kodu": figure_out,
        "figure_svg": figure_out,
        "dogru_cevap": getattr(result, "correct_option", "") or "",
        "correct_option": getattr(result, "correct_option", "") or "",
        "detayli_cozum": solution_out,
        "solution": solution_out,
        "raw_text": result.raw_text,
        "error": result.error,
        "engine": getattr(result, "engine", "tesseract"),
        "image_hash": img_hash,
        "image_phash": img_phash,
        "content_hash": c_hash,
        "duplicate": duplicate_payload(dup, match) if dup else None,
        "optionsVisual": options_visual,
        "options_are_images": options_visual,
        "optionImageDataUrls": option_data_urls,
        "optionBoxes": {
            k: list(v)
            for k, v in (getattr(result, "option_boxes", None) or {}).items()
        },
    }
    if classified is not None and classified.source != "fallback":
        payload["suggested_topic_id"] = classified.topic.id
        payload["suggested_subject_id"] = classified.topic.subject_id
        payload["suggested_topic_name"] = classified.topic.name
        payload["topic_confidence"] = classified.confidence
        payload["topic_source"] = classified.source
    return JsonResponse(
        payload,
        json_dumps_params={"ensure_ascii": False},
        charset="utf-8",
    )


@login_required
@staff_required
def panel_subject(request: HttpRequest, subject_id: int) -> HttpResponse:
    subject = get_object_or_404(Subject, pk=subject_id)
    topics = subject.topics.order_by("sort_order", "name", "id")
    question_count = Question.objects.filter(topic__subject=subject).count()
    return render(
        request,
        "panel/topics.html",
        {
            "subject": subject,
            "topics": topics,
            "question_count": question_count,
            "page_title": subject.name,
        },
    )


def _unique_topic_slug(
    subject: Subject, base: str, *, exclude_pk: int | None = None
) -> str:
    slug = (base or "konu").strip().lower()[:64]
    if not slug:
        slug = "konu"
    candidate = slug
    n = 2
    while True:
        qs = Topic.objects.filter(subject=subject, slug=candidate)
        if exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if not qs.exists():
            return candidate
        candidate = f"{slug}_{n}"[:64]
        n += 1


def _parse_subtopics(raw: str) -> list[str]:
    items: list[str] = []
    for line in (raw or "").replace("\r\n", "\n").split("\n"):
        for part in line.split(","):
            s = part.strip()
            if s and s not in items:
                items.append(s)
    return items


def _topic_from_post(
    request: HttpRequest, subject: Subject, topic: Topic | None
) -> Topic:
    name = (request.POST.get("name") or "").strip()
    slug_raw = (request.POST.get("slug") or "").strip()
    subtopics = _parse_subtopics(request.POST.get("subtopics", ""))
    is_active = request.POST.get("is_active") == "on"

    obj = topic or Topic(subject=subject)
    obj.name = name
    base_slug = slugify(slug_raw, allow_unicode=False) if slug_raw else slugify(
        name, allow_unicode=False
    )
    if not base_slug:
        base_slug = f"{subject.slug}_konu"
    if topic and not slug_raw:
        obj.slug = topic.slug
    elif not slug_raw and not topic:
        prefixed = f"{subject.slug}_{base_slug}"[:64]
        obj.slug = _unique_topic_slug(subject, prefixed)
    else:
        obj.slug = _unique_topic_slug(
            subject, base_slug, exclude_pk=obj.pk if obj.pk else None
        )
    obj.subtopics = subtopics
    # Kapasite konu workspace'te ayarlanır; yeni konuda model default (20) kalır.
    if "questions_per_test" in request.POST:
        try:
            questions_per_test = int(request.POST.get("questions_per_test") or 20)
        except ValueError:
            questions_per_test = 20
        obj.questions_per_test = max(1, min(200, questions_per_test))
    obj.is_active = is_active
    if not topic:
        last = subject.topics.order_by("-sort_order").values_list(
            "sort_order", flat=True
        ).first()
        obj.sort_order = (last or 0) + 1
    return obj


def _renumber_topic_sort_orders(subject: Subject) -> None:
    """Keep remaining topics on contiguous 1..N sort orders."""
    topics = list(subject.topics.order_by("sort_order", "name", "id"))
    with transaction.atomic():
        for sort_order, topic in enumerate(topics, start=1):
            if topic.sort_order != sort_order:
                topic.sort_order = sort_order
                topic.save(update_fields=["sort_order"])


def _reorder_topics(subject: Subject, topic_ids: list[str]) -> bool:
    """Persist a complete drag-and-drop topic order as contiguous values."""
    topics = list(subject.topics.order_by("sort_order", "name", "id"))
    expected_ids = {str(topic.id) for topic in topics}
    if len(topic_ids) != len(topics) or set(topic_ids) != expected_ids:
        return False

    by_id = {str(topic.id): topic for topic in topics}
    with transaction.atomic():
        for sort_order, topic_id in enumerate(topic_ids, start=1):
            topic = by_id[topic_id]
            if topic.sort_order != sort_order:
                topic.sort_order = sort_order
                topic.save(update_fields=["sort_order"])
    return True


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_topic_edit(
    request: HttpRequest, subject_id: int, topic_id: int | None = None
) -> HttpResponse:
    subject = get_object_or_404(Subject, pk=subject_id)
    topic = (
        get_object_or_404(Topic, pk=topic_id, subject=subject)
        if topic_id
        else None
    )
    if request.method == "POST":
        draft = _topic_from_post(request, subject, topic)
        if not draft.name:
            messages.error(request, "Konu adı gerekli.")
            topic = draft
        else:
            draft.save()
            messages.success(request, f"“{draft.name}” kaydedildi.")
            return redirect("panel_subject", subject_id=subject.id)
    return render(
        request,
        "panel/topic_form.html",
        {
            "subject": subject,
            "topic": topic,
            "page_title": "Konu düzenle" if topic else "Yeni konu",
        },
    )


@login_required
@staff_required
@require_POST
def panel_topic_reorder(request: HttpRequest, subject_id: int) -> HttpResponse:
    subject = get_object_or_404(Subject, pk=subject_id)
    topic_ids = request.POST.getlist("topic_ids")
    if _reorder_topics(subject, topic_ids):
        messages.success(request, "Konu sırası güncellendi.")
        return HttpResponse(status=204)
    return HttpResponseBadRequest("Geçersiz konu sırası.")


@login_required
@staff_required
@require_POST
def panel_topic_delete(
    request: HttpRequest, subject_id: int, topic_id: int
) -> HttpResponse:
    """Konuyu ve bağlı soru/bilgi/test/grupları sil."""
    subject = get_object_or_404(Subject, pk=subject_id)
    topic = get_object_or_404(Topic, pk=topic_id, subject=subject)
    name = topic.name
    if refuse_delete(request, topic.questions.all()):
        return redirect("panel_subject", subject_id=subject.id)
    q_count = topic.questions.count()
    topic.delete()
    _renumber_topic_sort_orders(subject)
    messages.success(
        request,
        f"“{name}” silindi"
        + (f" ({q_count} soru dahil)." if q_count else "."),
    )
    return redirect("panel_subject", subject_id=subject.id)


@login_required
@staff_required
@require_POST
def panel_topic_toggle(request: HttpRequest, topic_id: int) -> HttpResponse:
    topic = get_object_or_404(Topic, pk=topic_id)
    topic.is_active = not topic.is_active
    topic.save(update_fields=["is_active"])
    return render(
        request,
        "panel/partials/topic_row.html",
        {"topic": topic, "subject": topic.subject},
    )


@login_required
@staff_required
@require_POST
def panel_topic_capacity(request: HttpRequest, topic_id: int) -> HttpResponse:
    """Test başına soru sayısını güncelle ve testleri yeniden dengele."""
    topic = get_object_or_404(Topic, pk=topic_id)
    raw = request.POST.get("questions_per_test", "").strip()
    try:
        capacity = int(raw)
    except ValueError:
        messages.error(request, "Geçerli bir sayı girin.")
        return redirect("panel_topic", topic_id=topic.id, tab="tests")

    if capacity < 1 or capacity > 200:
        messages.error(request, "Soru sayısı 1–200 arasında olmalı.")
        return redirect("panel_topic", topic_id=topic.id, tab="tests")

    old = topic.questions_per_test
    topic.questions_per_test = capacity
    topic.save(update_fields=["questions_per_test"])
    summary = rebalance_topic_tests(topic)
    extra = []
    if summary["created"]:
        extra.append(f"{summary['created']} yeni test")
    if summary["removed"]:
        extra.append(f"{summary['removed']} boş test silindi")
    extra_txt = f" ({', '.join(extra)})" if extra else ""
    messages.success(
        request,
        f"Test başına {old} → {capacity} soru. "
        f"{summary['questions']} soru {summary['tests']} teste dağıtıldı"
        f"{extra_txt}.",
    )
    return redirect("panel_topic", topic_id=topic.id, tab="tests")


def _build_question_list_blocks(questions_qs):
    """Olay grubu sorularını liste ekranında görsel bloklar halinde grupla."""
    questions = list(questions_qs)
    by_scenario: dict[int, list] = {}
    standalone: list = []
    for q in questions:
        if q.scenario_id:
            by_scenario.setdefault(q.scenario_id, []).append(q)
        else:
            standalone.append(q)

    blocks: list[dict] = []
    if by_scenario:
        scenario_ids = list(by_scenario.keys())
        totals = dict(
            QuestionScenario.objects.filter(pk__in=scenario_ids)
            .annotate(cnt=Count("questions"))
            .values_list("id", "cnt")
        )
        scenarios = QuestionScenario.objects.filter(pk__in=scenario_ids).order_by(
            "sort_order", "id"
        )
        for scenario in scenarios:
            group = sorted(
                by_scenario[scenario.id],
                key=lambda q: (q.scenario_order, q.id),
            )
            total = totals.get(scenario.id, len(group))
            blocks.append(
                {
                    "type": "scenario",
                    "scenario": scenario,
                    "questions": group,
                    "shown_count": len(group),
                    "total_count": total,
                }
            )

    for q in sorted(standalone, key=lambda q: q.updated_at, reverse=True):
        blocks.append({"type": "single", "question": q})

    return blocks


@login_required
@staff_required
def panel_topic(
    request: HttpRequest, topic_id: int, tab: str = "lessons"
) -> HttpResponse:
    topic = get_object_or_404(
        Topic.objects.select_related("subject"), pk=topic_id
    )
    if tab not in {"lessons", "questions", "tests", "scenarios"}:
        # Eski "summary" bookmark → bilgi sekmesi
        return redirect("panel_topic", topic_id=topic.id, tab="lessons")

    lessons = topic.lessons.order_by("sort_order", "id")
    questions = topic.questions.select_related("scenario").prefetch_related(
        "tests"
    ).order_by("-updated_at")
    if tab == "tests":
        from .test_grouping import merge_duplicate_titled_tests
        from .topic_slots import ensure_topic_test_slots

        merge_duplicate_titled_tests(topic)
        ensure_topic_test_slots(topic, migrate_legacy=True)
    tests = topic.tests.prefetch_related("questions").order_by("created_at", "id")
    scenarios = topic.question_scenarios.annotate(
        question_count=Count("questions")
    ).order_by("sort_order", "id")

    selected_test_id = (request.GET.get("test_id") or "").strip()
    selected_test = None
    questions_filter_label = "Tümü"
    if tab == "questions" and selected_test_id:
        if selected_test_id == "none":
            questions = questions.filter(tests__isnull=True)
            questions_filter_label = "Teste atanmamış"
        elif selected_test_id.isdigit():
            selected_test = topic.tests.filter(pk=int(selected_test_id)).first()
            if selected_test is not None:
                questions = questions.filter(tests=selected_test).distinct()
                questions_filter_label = selected_test.title

    questions_published_count = questions.filter(is_published=True).count()
    question_blocks = (
        _build_question_list_blocks(questions) if tab == "questions" else []
    )

    return render(
        request,
        "panel/topic_workspace.html",
        {
            "topic": topic,
            "subject": topic.subject,
            "tab": tab,
            "lessons": lessons,
            "questions": questions,
            "question_blocks": question_blocks,
            "questions_published_count": questions_published_count,
            "tests": tests,
            "scenarios": scenarios,
            "selected_test": selected_test,
            "selected_test_id": selected_test_id,
            "questions_filter_label": questions_filter_label,
            "page_title": topic.name,
        },
    )


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_lesson_edit(
    request: HttpRequest, topic_id: int, lesson_id: int | None = None
) -> HttpResponse:
    topic = get_object_or_404(Topic, pk=topic_id)
    lesson = (
        get_object_or_404(TopicLesson, pk=lesson_id, topic=topic)
        if lesson_id
        else None
    )

    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        body = request.POST.get("body", "").strip()
        sort_order = int(request.POST.get("sort_order") or 0)
        is_published = request.POST.get("is_published") == "on"
        if not title or not body:
            return HttpResponseBadRequest("Başlık ve içerik zorunlu.")

        if lesson is None:
            lesson = TopicLesson(topic=topic, public_id=_pid("les"))
        lesson.title = title
        lesson.body = body
        lesson.sort_order = sort_order
        lesson.is_published = is_published
        if request.POST.get("clear_image") == "on" and lesson.image:
            lesson.image.delete(save=False)
            lesson.image = None
        elif request.FILES.get("image"):
            lesson.image = request.FILES["image"]
        lesson.save()
        return redirect("panel_topic", topic_id=topic.id, tab="lessons")

    # New lesson: default Sıra to max(existing)+1 (not 0).
    if lesson is None:
        last = topic.lessons.order_by("-sort_order").values_list(
            "sort_order", flat=True
        ).first()
        default_sort_order = (last or 0) + 1
    else:
        default_sort_order = lesson.sort_order

    return render(
        request,
        "panel/lesson_form.html",
        {
            "topic": topic,
            "subject": topic.subject,
            "lesson": lesson,
            "default_sort_order": default_sort_order,
            "page_title": "Bilgi kartı" if lesson else "Yeni bilgi",
        },
    )


def _reorder_lessons(topic: Topic, lesson_ids: list[str]) -> bool:
    """Persist a complete drag-and-drop lesson order as contiguous values."""
    lessons = list(topic.lessons.order_by("sort_order", "id"))
    expected_ids = {str(lesson.id) for lesson in lessons}
    if len(lesson_ids) != len(lessons) or set(lesson_ids) != expected_ids:
        return False

    by_id = {str(lesson.id): lesson for lesson in lessons}
    with transaction.atomic():
        for sort_order, lesson_id in enumerate(lesson_ids, start=1):
            lesson = by_id[lesson_id]
            if lesson.sort_order != sort_order:
                lesson.sort_order = sort_order
                lesson.save(update_fields=["sort_order"])
    return True


@login_required
@staff_required
@require_POST
def panel_lesson_delete(request: HttpRequest, lesson_id: int) -> HttpResponse:
    lesson = get_object_or_404(TopicLesson, pk=lesson_id)
    topic_id = lesson.topic_id
    lesson.delete()
    return redirect("panel_topic", topic_id=topic_id, tab="lessons")


@login_required
@staff_required
@require_POST
def panel_lesson_reorder(request: HttpRequest, topic_id: int) -> HttpResponse:
    topic = get_object_or_404(Topic, pk=topic_id)
    lesson_ids = request.POST.getlist("lesson_ids")
    if _reorder_lessons(topic, lesson_ids):
        return HttpResponse(status=204)
    return HttpResponseBadRequest("Geçersiz bilgi kartı sırası.")


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_summary_card_edit(
    request: HttpRequest, topic_id: int, card_id: int | None = None
) -> HttpResponse:
    """Eski özet kart URL'leri → konu bilgi sekmesi."""
    get_object_or_404(Topic, pk=topic_id)
    return redirect("panel_topic", topic_id=topic_id, tab="lessons")


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_summary_card_studio(
    request: HttpRequest, card_id: int | None = None
) -> HttpResponse:
    """Eski özet stüdyo → konu bilgi sekmesi (bookmark soft redirect)."""
    if card_id:
        card = (
            TopicSummaryCard.objects.select_related("topic")
            .filter(pk=card_id)
            .first()
        )
        if card is not None:
            return redirect(
                "panel_topic", topic_id=card.topic_id, tab="lessons"
            )
    topic_raw = (request.GET.get("topic") or "").strip()
    if topic_raw.isdigit():
        topic = Topic.objects.filter(pk=int(topic_raw)).first()
        if topic is not None:
            return redirect("panel_topic", topic_id=topic.id, tab="lessons")
    return redirect("panel_home")


@login_required
@staff_required
@require_POST
def panel_summary_card_delete(request: HttpRequest, card_id: int) -> HttpResponse:
    """Eski silme URL'si → konu bilgi sekmesi (silme yapılmaz)."""
    card = TopicSummaryCard.objects.filter(pk=card_id).first()
    if card is not None:
        return redirect("panel_topic", topic_id=card.topic_id, tab="lessons")
    return redirect("panel_home")


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_scenario_edit(
    request: HttpRequest, topic_id: int, scenario_id: int | None = None
) -> HttpResponse:
    topic = get_object_or_404(Topic, pk=topic_id)
    scenario = (
        get_object_or_404(QuestionScenario, pk=scenario_id, topic=topic)
        if scenario_id
        else None
    )

    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        stem = request.POST.get("stem", "").strip()
        try:
            sort_order = int(request.POST.get("sort_order") or 0)
        except (TypeError, ValueError):
            sort_order = 0
        is_published = request.POST.get("is_published") == "on"
        if not title or not stem:
            return HttpResponseBadRequest("Başlık ve ortak olay metni zorunlu.")

        if scenario is None:
            scenario = QuestionScenario(topic=topic)
        scenario.title = title
        scenario.stem = stem
        scenario.sort_order = max(0, sort_order)
        scenario.is_published = is_published
        scenario.save()
        messages.success(request, "Olay grubu kaydedildi.")
        return redirect("panel_topic", topic_id=topic.id, tab="scenarios")

    linked_question_count = (
        scenario.questions.count() if scenario is not None else 0
    )
    return render(
        request,
        "panel/scenario_form.html",
        {
            "topic": topic,
            "subject": topic.subject,
            "scenario": scenario,
            "linked_question_count": linked_question_count,
            "page_title": "Olay grubu" if scenario else "Yeni olay grubu",
        },
    )


@login_required
@staff_required
@require_POST
def panel_scenario_delete(
    request: HttpRequest, scenario_id: int
) -> HttpResponse:
    scenario = get_object_or_404(QuestionScenario, pk=scenario_id)
    topic_id = scenario.topic_id
    scenario.delete()
    messages.success(request, "Olay grubu silindi. Bağlı sorular bağımsız kaldı.")
    return redirect("panel_topic", topic_id=topic_id, tab="scenarios")


def _apply_question_scenario(
    question: Question, topic: Topic, post
) -> None:
    raw = (post.get("scenario_id") or "").strip()
    if raw.isdigit():
        scenario = QuestionScenario.objects.filter(
            pk=int(raw), topic=topic
        ).first()
        question.scenario = scenario
    else:
        question.scenario = None
    try:
        question.scenario_order = max(0, int(post.get("scenario_order") or 0))
    except (TypeError, ValueError):
        question.scenario_order = 0


def _preview_field_options(question, form_options: dict | None) -> dict[str, str]:
    """Önizleme — placeholder veya bozuk OCR olmayan şık metinleri."""
    placeholders = {"", "—", "-", "Görsel şık"}
    out: dict[str, str] = {}
    for letter in "ABCDE":
        raw = ""
        if isinstance(form_options, dict):
            raw = (form_options.get(letter) or "").strip()
        elif question:
            raw = (getattr(question, f"option_{letter.lower()}", "") or "").strip()
        if raw in placeholders or _option_is_corrupt(raw):
            out[letter] = ""
        else:
            out[letter] = raw
    return out


def _preview_solution_text(question, form_bootstrap: dict | None) -> str:
    boot = form_bootstrap or {}
    raw = (boot.get("solution") if isinstance(boot, dict) else "") or ""
    if not raw and question:
        raw = getattr(question, "solution", "") or ""
    return str(raw).strip()


@login_required
@staff_required
@require_POST
def panel_normalize_paste(request: HttpRequest) -> JsonResponse:
    """Panel yapıştırma — Python normalizasyon (tek kaynak)."""
    import json

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Geçersiz JSON"}, status=400)
    field = str(payload.get("field") or "solution").strip()
    text = str(payload.get("text") or "")
    html = str(payload.get("html") or "")
    try:
        normalized = normalize_panel_paste_field(field, text, html=html)
    except Exception:  # noqa: BLE001
        return JsonResponse({"error": "Normalizasyon başarısız"}, status=500)
    return JsonResponse({"text": normalized})


def _is_pending_telegram_question(question: Question | None) -> bool:
    return bool(
        question
        and question.pk
        and question.submission_source == Question.SUBMISSION_SOURCE_TELEGRAM
        and not question.is_published
    )


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_question_edit(
    request: HttpRequest, topic_id: int, question_id: int | None = None
) -> HttpResponse:
    url_topic = get_object_or_404(Topic, pk=topic_id)
    question = (
        get_object_or_404(Question, pk=question_id) if question_id else None
    )
    topic = question.topic if question else url_topic
    if request.method == "GET":
        prepare_question_for_panel(question)
        if question and question.pk:
            maybe_backfill_question_options(question)
            maybe_auto_repair_question_on_panel_get(question)

    subjects = Subject.objects.filter(is_active=True).kpss_bank().order_by(
        "sort_order", "name"
    )
    topics = topic.subject.topics.filter(is_active=True).order_by(
        "sort_order", "name"
    )

    if request.method == "POST":
        was_pending_telegram = _is_pending_telegram_question(question)
        stem = request.POST.get("stem", "").strip()
        force_duplicate = request.POST.get("force_duplicate") == "1"
        map_template = request.POST.get("map_template", "").strip()
        try:
            map_markers = validate_map_markers(
                map_template,
                request.POST.get("map_markers", "[]"),
            )
        except ValidationError as exc:
            return HttpResponseBadRequest(" ".join(exc.messages))

        if not stem:
            return HttpResponseBadRequest("Soru metni zorunlu.")

        topic_raw = request.POST.get("topic_id") or str(topic.id)
        if not topic_raw.isdigit():
            return HttpResponseBadRequest("Geçerli bir konu seçin.")
        target_topic = get_object_or_404(
            Topic, pk=int(topic_raw), is_active=True
        )

        if question is None:
            question = Question(topic=target_topic, public_id=_pid("q"))
        elif question.topic_id != target_topic.id:
            for old_test in question.topic.tests.filter(questions=question):
                old_test.questions.remove(question)
            question.topic = target_topic

        question.subtopic = request.POST.get("subtopic", "").strip()
        question.stem = stem
        question.option_a = request.POST.get("option_a", "")
        question.option_b = request.POST.get("option_b", "")
        question.option_c = request.POST.get("option_c", "")
        question.option_d = request.POST.get("option_d", "")
        question.option_e = request.POST.get("option_e", "")
        if not all(
            [
                question.option_a,
                question.option_b,
                question.option_c,
                question.option_d,
                question.option_e,
            ]
        ):
            return HttpResponseBadRequest("KPSS soruları A–E beş şık gerektirir.")
        option_table = (request.POST.get("option_table") or Question.OPTION_TABLE_NONE).strip()
        if option_table not in {
            Question.OPTION_TABLE_NONE,
            Question.OPTION_TABLE_DUAL,
            Question.OPTION_TABLE_TRIPLE,
        }:
            option_table = Question.OPTION_TABLE_NONE
        question.option_table = option_table
        correct_option = normalize_correct_option(
            request.POST.get("correct_option", "")
        )
        if request.POST.get("is_published") == "on" and not correct_option:
            return HttpResponseBadRequest(
                "Yayınlamak için doğru cevabı (A–E) seçmelisiniz."
            )
        question.correct_option = correct_option
        question.solution = request.POST.get("solution", "")
        normalize_question_for_storage(question)
        question.is_published = request.POST.get("is_published") == "on"
        question.osym_sordu = request.POST.get("osym_sordu") == "on"
        osym_cikmis_raw = normalize_osym_cikmis_label(
            request.POST.get("osym_cikmis_adi", "")
        )
        if question.osym_sordu and not osym_cikmis_raw:
            return HttpResponseBadRequest(
                "ÖSYM sordu işaretli — hangi çıkmış soru olduğunu yazın."
            )
        if question.osym_sordu and osym_cikmis_raw:
            from .osym_archive import resolve_to_catalog_key

            osym_cikmis_raw = resolve_to_catalog_key(osym_cikmis_raw) or osym_cikmis_raw
        question.osym_cikmis_adi = osym_cikmis_raw if question.osym_sordu else ""
        question.tag_kronoloji = request.POST.get("tag_kronoloji") == "on"
        question.tag_padisah_antlasma = (
            request.POST.get("tag_padisah_antlasma") == "on"
        )
        question.tag_celdirici = request.POST.get("tag_celdirici") == "on"
        from .special_question_tags import apply_auto_tags

        apply_auto_tags(question, only_raise=True)
        stem_image_position = request.POST.get(
            "stem_image_position", Question.STEM_IMAGE_BELOW
        )
        if stem_image_position not in {
            Question.STEM_IMAGE_ABOVE,
            Question.STEM_IMAGE_BELOW,
        }:
            stem_image_position = Question.STEM_IMAGE_BELOW
        question.map_template = map_template
        question.map_markers = map_markers
        if map_template:
            question.stem_image_position = Question.STEM_IMAGE_BELOW
        else:
            question.stem_image_position = stem_image_position
        figure_svg = _sanitize_figure_svg(
            request.POST.get("figure_svg", "")
        )
        if figure_svg and stem:
            figure_svg = repair_equality_ticks(figure_svg, stem)
        question.figure_svg = figure_svg
        question.solution_figure_svg = _sanitize_figure_svg(
            request.POST.get("solution_figure_svg", "")
        )

        image_hash = (request.POST.get("source_image_hash") or "").strip()
        image_phash_val = (request.POST.get("source_image_phash") or "").strip()
        if map_template:
            question.source_image_hash = ""
            question.source_image_phash = ""
        else:
            if image_hash:
                question.source_image_hash = image_hash
            if image_phash_val:
                question.source_image_phash = image_phash_val

        c_hash = content_fingerprint(
            question.stem,
            question.option_a,
            question.option_b,
            question.option_c,
            question.option_d,
            question.option_e,
        )
        s_hash = stem_fingerprint(question.stem)
        # create vs update: unsaved Question has pk=None; existing row has pk.
        # Duplicate hard-block is only for *new* uploads — editing an existing
        # question (e.g. solution) must not be blocked by a sibling with the
        # same stem. exclude_pk already skips self; sibling matches soft-warn.
        is_update = question.pk is not None
        dup, match = find_duplicate_question(
            content_hash=c_hash,
            stem_hash=s_hash,
            image_hash=question.source_image_hash,
            exclude_pk=question.pk,
            require_options=bool(
                question.option_a and question.option_b and question.option_c
            ),
            stem=question.stem,
            option_a=question.option_a,
            option_b=question.option_b,
            option_c=question.option_c,
            option_d=question.option_d,
            option_e=question.option_e,
        )
        if dup and not force_duplicate and not is_update:
            info = duplicate_payload(dup, match)
            messages.error(
                request,
                duplicate_flash_html(info),
                extra_tags="html",
            )
            return redirect("panel_question_new", topic_id=target_topic.id)

        if map_template:
            rendered = render_map_question(map_template, map_markers)
            _discard_question_image(question)
            question.image.save(
                f"map_{question.public_id}.png",
                ContentFile(rendered),
                save=False,
            )
        else:
            # OCR alanı name="image" — asla kalıcı saklanmaz (yalnızca stem_image veya keep).
            stem_image = request.FILES.get("stem_image")
            keep_existing = request.POST.get("keep_image") == "1"
            if stem_image:
                _discard_question_image(question)
                question.image.save(
                    f"stem_{question.public_id}_{stem_image.name}",
                    stem_image,
                    save=False,
                )
            elif not keep_existing:
                # «Mevcut görseli koru» yoksa Telegram/OCR fotoğrafı diskten silinir.
                # Geometri için figure_svg (vektör) yeterli; tarama PNG'si tutulmaz.
                _discard_question_image(question)

        solution_image = request.FILES.get("solution_image")
        if solution_image:
            _discard_solution_image(question)
            question.solution_image.save(
                f"solution_{question.public_id}_{solution_image.name}",
                solution_image,
                save=False,
            )
        elif request.POST.get("clear_solution_image") == "1":
            _discard_solution_image(question)
        else:
            # figure_svg güncellenince eski OCR overlay PNG'si uyumsuz kalır.
            _discard_stale_geometry_solution_overlay(
                question, figure_svg=figure_svg
            )

        _apply_option_images_from_request(question, request)
        _apply_question_scenario(question, target_topic, request.POST)
        question.save()
        if question.osym_sordu and question.osym_cikmis_adi:
            record_osym_cikmis_oneri(question.osym_cikmis_adi)
        refresh_question_embedding(question)
        reviewed_reports = mark_question_error_reports_reviewed(question)

        assignment = request.POST.get("test_assignment", "auto")
        test = assign_question_to_test(question, target_topic, assignment)

        if dup and (force_duplicate or is_update):
            messages.warning(
                request,
                f"Uyarı: benzer soru varken kaydedildi (önceki: {dup.public_id}).",
            )
        reviewed_suffix = (
            f" {reviewed_reports} hata bildirimi incelendi olarak işaretlendi."
            if reviewed_reports
            else ""
        )
        if was_pending_telegram:
            if question.is_published:
                messages.success(
                    request,
                    f"{question.public_id} yayınlandı → {test.title} "
                    f"({test.questions.count()}/{target_topic.questions_per_test or 20}). "
                    "Onay bekleyen listeden çıktı."
                    + reviewed_suffix,
                )
            else:
                messages.success(
                    request,
                    f"{question.public_id} taslak kaydedildi — yayınlamak için "
                    "«Yayında» işaretleyip tekrar kaydedin."
                    + reviewed_suffix,
                )
            return redirect("panel_pending_questions")

        messages.success(
            request,
            f"Soru kaydedildi → {test.title} "
            f"({test.questions.count()}/{target_topic.questions_per_test or 20}). "
            "Uygulamalar birkaç saniye içinde güncellenir."
            + reviewed_suffix,
        )
        return redirect("panel_topic", topic_id=target_topic.id, tab="questions")

    current_test = None
    selected_test_assignment = "auto"
    entry_mode = "edit" if question and question.pk else "manual"
    if question:
        current_test = (
            topic.tests.filter(questions=question)
            .order_by("-created_at")
            .first()
        )
    elif request.method == "GET":
        draft = _pop_ocr_draft(request, topic.id)
        if draft:
            question = _question_from_draft(draft)
            entry_mode = "ocr"
            selected_test_assignment = draft.get("test_assignment", "auto") or "auto"
            if str(selected_test_assignment).isdigit():
                current_test = topic.tests.filter(
                    pk=int(selected_test_assignment)
                ).first()
        else:
            prefs = _pop_manual_prefs(request, topic.id)
            if prefs:
                selected_test_assignment = prefs.get("test_assignment", "auto") or "auto"
                if str(selected_test_assignment).isdigit():
                    current_test = topic.tests.filter(
                        pk=int(selected_test_assignment)
                    ).first()
    test_dd = tests_for_dropdown(
        topic,
        selected_test_id=current_test.id if current_test else None,
    )
    scenarios = topic.question_scenarios.order_by("sort_order", "id")

    topic_subtopics = {
        str(t.pk): list(t.subtopics or [])
        for t in Topic.objects.filter(is_active=True).only("pk", "subtopics")
    }

    form_bootstrap = question_form_bootstrap(question) if question else {}
    form_options = form_bootstrap.get("options") if form_bootstrap else None
    if not form_options and question:
        form_options = panel_form_options(question)
    preview_options = _preview_field_options(question, form_options)
    preview_solution = _preview_solution_text(question, form_bootstrap)

    preview_seed = {
        "stem": (question.stem or "").strip() if question else "",
        "solution": preview_solution,
        "options": preview_options,
        "correct_option": (form_bootstrap.get("correct_option") or "")
        if form_bootstrap
        else "",
    }

    return render(
        request,
        "panel/question_form.html",
        {
            "topic": topic,
            "topics": topics,
            "subjects": subjects,
            "subject": topic.subject,
            "question": question,
            "test_dd": test_dd,
            "scenarios": scenarios,
            "scenarios_json": [
                {"id": s.id, "title": s.title, "stem": s.stem}
                for s in scenarios
            ],
            "current_test": current_test,
            "topic_subtopics_json": topic_subtopics,
            "map_markers_json": list(question.map_markers or [])
            if question
            else [],
            "map_templates_json": _map_templates_for_editor(),
            "map_template_choices": map_template_choices(),
            "page_title": "Soru düzenle"
            if question and question.pk
            else ("Görselden soru" if entry_mode == "ocr" else "Manuel soru ekle"),
            "selected_test_assignment": selected_test_assignment,
            "entry_mode": entry_mode,
            "pending_telegram_review": _is_pending_telegram_question(question),
            "osym_cikmis_suggestions": osym_cikmis_suggestions(),
            "form_options": form_options,
            "form_bootstrap": form_bootstrap,
            "preview_options": preview_options,
            "preview_solution": preview_solution,
            "preview_option_items": [
                {"letter": letter, "text": preview_options.get(letter, "")}
                for letter in "ABCDE"
            ],
            "preview_seed": preview_seed,
        },
    )


@login_required
@staff_required
@require_POST
def panel_question_delete(
    request: HttpRequest, question_id: int
) -> HttpResponse:
    question = get_object_or_404(Question, pk=question_id)
    topic_id = question.topic_id
    if refuse_delete(request, [question]):
        return redirect("panel_topic", topic_id=topic_id, tab="questions")
    question.delete()
    messages.success(request, "Soru silindi.")
    return redirect("panel_topic", topic_id=topic_id, tab="questions")


def _copy_question_image(source: Question, dest: Question) -> None:
    """Kaynak sorunun görselini yeni kayda dosya olarak kopyala."""
    if not source.image:
        return
    try:
        source.image.open("rb")
        data = source.image.read()
    except Exception:  # noqa: BLE001
        return
    finally:
        try:
            source.image.close()
        except Exception:  # noqa: BLE001
            pass
    if not data:
        return
    name = source.image.name.rsplit("/", 1)[-1]
    dest.image.save(
        f"copy_{dest.public_id}_{name}",
        ContentFile(data),
        save=False,
    )


def _copy_option_images(source: Question, dest: Question) -> None:
    """Kaynak sorunun A–E şık görsellerini yeni kayda kopyala."""
    for letter in "ABCDE":
        field_name = f"option_{letter.lower()}_image"
        src_field = getattr(source, field_name)
        if not src_field:
            continue
        try:
            src_field.open("rb")
            data = src_field.read()
        except Exception:  # noqa: BLE001
            continue
        finally:
            try:
                src_field.close()
            except Exception:  # noqa: BLE001
                pass
        if not data:
            continue
        name = src_field.name.rsplit("/", 1)[-1]
        getattr(dest, field_name).save(
            f"copy_{dest.public_id}_{name}",
            ContentFile(data),
            save=False,
        )


def _copy_solution_image(source: Question, dest: Question) -> None:
    """Kaynak sorunun çözüm görselini yeni kayda kopyala."""
    if not source.solution_image:
        return
    try:
        source.solution_image.open("rb")
        data = source.solution_image.read()
    except Exception:  # noqa: BLE001
        return
    finally:
        try:
            source.solution_image.close()
        except Exception:  # noqa: BLE001
            pass
    if not data:
        return
    name = source.solution_image.name.rsplit("/", 1)[-1]
    dest.solution_image.save(
        f"copy_{dest.public_id}_{name}",
        ContentFile(data),
        save=False,
    )


@login_required
@staff_required
@require_POST
def panel_question_copy(
    request: HttpRequest, question_id: int
) -> HttpResponse:
    """Mevcut soruyu yeni public_id ile çoğalt — istatistikler sıfırlanır."""
    source = get_object_or_404(Question, pk=question_id)
    copy = Question(
        public_id=_pid("q"),
        topic=source.topic,
        subtopic=source.subtopic,
        stem=source.stem,
        stem_image_position=source.stem_image_position,
        figure_svg=source.figure_svg,
        solution_figure_svg=source.solution_figure_svg,
        map_template=source.map_template,
        map_markers=list(source.map_markers or []),
        option_a=source.option_a,
        option_b=source.option_b,
        option_c=source.option_c,
        option_d=source.option_d,
        option_e=source.option_e,
        options_are_images=source.options_are_images,
        option_table=source.option_table,
        correct_option=source.correct_option,
        solution=source.solution,
        is_published=source.is_published,
        difficulty=Question.DIFFICULTY_MEDIUM,
        osym_sordu=source.osym_sordu,
        osym_cikmis_adi=source.osym_cikmis_adi,
        tag_kronoloji=source.tag_kronoloji,
        tag_padisah_antlasma=source.tag_padisah_antlasma,
        tag_celdirici=source.tag_celdirici,
        content_hash=source.content_hash,
        stem_hash=source.stem_hash,
        source_image_hash=source.source_image_hash,
        scenario=source.scenario,
        scenario_order=(source.scenario_order + 1) if source.scenario_id else 0,
    )
    _copy_question_image(source, copy)
    _copy_option_images(source, copy)
    _copy_solution_image(source, copy)
    copy.save()
    refresh_question_embedding(copy)
    test = assign_question_to_test(copy, source.topic, "auto")
    messages.success(
        request,
        f"Soru kopyalandı → {copy.public_id} ({test.title}). "
        "İstediğiniz alanları düzenleyip kaydedin.",
    )
    return redirect(
        "panel_question_edit",
        topic_id=source.topic_id,
        question_id=copy.id,
    )


@login_required
@staff_required
@require_POST
def panel_question_bulk_delete(
    request: HttpRequest, topic_id: int
) -> HttpResponse:
    """Konuya ait seçili soruları toplu sil."""
    topic = get_object_or_404(Topic, pk=topic_id)
    raw_ids = request.POST.getlist("ids")
    ids: list[int] = []
    for raw in raw_ids:
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    if not ids:
        messages.warning(request, "Silmek için en az bir soru seçin.")
        return redirect("panel_topic", topic_id=topic.id, tab="questions")

    qs = Question.objects.filter(topic=topic, pk__in=ids)
    if refuse_delete(request, qs):
        return redirect("panel_topic", topic_id=topic.id, tab="questions")
    count = qs.count()
    if count:
        qs.delete()
        messages.success(request, f"{count} soru silindi.")
    else:
        messages.warning(request, "Seçilen sorular bulunamadı.")
    return redirect("panel_topic", topic_id=topic.id, tab="questions")


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_test_edit(
    request: HttpRequest, topic_id: int, test_id: int | None = None
) -> HttpResponse:
    topic = get_object_or_404(Topic, pk=topic_id)
    test = (
        get_object_or_404(TopicTest, pk=test_id, topic=topic)
        if test_id
        else None
    )
    pool = topic.questions.filter(is_published=True).order_by("public_id")

    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        if not title:
            return HttpResponseBadRequest("Başlık zorunlu.")

        # Aynı konuda aynı başlık → mevcut teste birleştir / üzerine yaz
        clash = (
            topic.tests.filter(title__iexact=title)
            .exclude(pk=test.pk if test else None)
            .order_by("-is_published", "id")
            .first()
        )
        if clash is not None and test is None:
            test = clash
        elif clash is not None and test is not None and clash.pk != test.pk:
            # Düzenlenen testin sorularını çakışan kayda taşı, çakışanı koru
            clash.questions.add(*test.questions.all())
            test.questions.clear()
            test.delete()
            test = clash
            messages.warning(
                request,
                f"«{title}» zaten vardı — sorular tek testte birleştirildi.",
            )

        if test is None:
            test = TopicTest(topic=topic, public_id=_pid("test"))

        test.title = title
        test.description = request.POST.get("description", "").strip()
        test.time_limit_minutes = int(
            request.POST.get("time_limit_minutes") or 0
        )
        test.is_published = request.POST.get("is_published") == "on"
        test.save()
        selected = request.POST.getlist("questions")
        test.questions.set(Question.objects.filter(pk__in=selected, topic=topic))
        from .test_grouping import merge_duplicate_titled_tests

        merge_duplicate_titled_tests(topic)
        return redirect("panel_topic", topic_id=topic.id, tab="tests")

    selected_ids = set()
    if test:
        selected_ids = set(test.questions.values_list("pk", flat=True))

    pool_data = [
        {
            "id": q.id,
            "public_id": q.public_id,
            "stem": q.stem or "",
            "options": {
                "A": q.option_a or "",
                "B": q.option_b or "",
                "C": q.option_c or "",
                "D": q.option_d or "",
                "E": q.option_e or "",
            },
            "correct": q.correct_option or "",
            "solution": q.solution or "",
        }
        for q in pool
    ]

    return render(
        request,
        "panel/test_form.html",
        {
            "topic": topic,
            "subject": topic.subject,
            "test": test,
            "pool": pool,
            "pool_data": pool_data,
            "selected_ids": selected_ids,
            "page_title": "Test düzenle" if test else "Yeni test",
        },
    )


@login_required
@staff_required
@require_POST
def panel_test_delete(request: HttpRequest, test_id: int) -> HttpResponse:
    test = get_object_or_404(TopicTest, pk=test_id)
    topic_id = test.topic_id
    test.delete()
    return redirect("panel_topic", topic_id=topic_id, tab="tests")


@login_required
@staff_required
def panel_announcement_list(request: HttpRequest) -> HttpResponse:
    items = Announcement.objects.all()[:100]
    ready, firebase_hint = firebase_ready()
    from .models import DeviceToken

    return render(
        request,
        "panel/announcements.html",
        {
            "announcements": items,
            "page_title": "Duyurular",
            "firebase_ready": ready,
            "firebase_hint": firebase_hint,
            "device_count": DeviceToken.objects.filter(is_active=True).count(),
        },
    )


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_announcement_edit(
    request: HttpRequest, announcement_id: int | None = None
) -> HttpResponse:
    item = (
        get_object_or_404(Announcement, pk=announcement_id)
        if announcement_id
        else None
    )
    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        body = request.POST.get("body", "").strip()
        if not title:
            return HttpResponseBadRequest("Başlık zorunlu.")
        if item is None:
            item = Announcement()
        item.title = title
        item.body = body
        item.is_published = request.POST.get("is_published") == "on"
        if request.POST.get("clear_image") == "on":
            item.image = None
        elif request.FILES.get("image"):
            item.image = request.FILES["image"]
        if not item.body.strip() and not item.image:
            return HttpResponseBadRequest(
                "Metin veya fotoğraftan en az biri gerekli."
            )
        item.save()
        messages.success(request, "Duyuru kaydedildi.")
        if request.POST.get("send_push") == "1":
            return _send_and_redirect(request, item)
        return redirect("panel_announcement_edit", announcement_id=item.id)

    ready, firebase_hint = firebase_ready()
    return render(
        request,
        "panel/announcement_form.html",
        {
            "announcement": item,
            "page_title": "Duyuru düzenle" if item else "Yeni duyuru",
            "firebase_ready": ready,
            "firebase_hint": firebase_hint,
        },
    )


@login_required
@staff_required
@require_POST
def panel_announcement_delete(
    request: HttpRequest, announcement_id: int
) -> HttpResponse:
    item = get_object_or_404(Announcement, pk=announcement_id)
    item.delete()
    messages.success(request, "Duyuru silindi.")
    return redirect("panel_announcement_list")


@login_required
@staff_required
@require_POST
def panel_announcement_send(
    request: HttpRequest, announcement_id: int
) -> HttpResponse:
    item = get_object_or_404(Announcement, pk=announcement_id)
    return _send_and_redirect(request, item)


def _send_and_redirect(request: HttpRequest, item: Announcement) -> HttpResponse:
    result = send_announcement_push(item)
    if result.ok:
        messages.success(
            request,
            f"Bildirim gönderildi (başarılı: {result.success}"
            f"{', konu OK' if result.topic_ok else ''}"
            f", hata: {result.failure}).",
        )
    else:
        messages.error(request, result.error or "Bildirim gönderilemedi.")
    return redirect("panel_announcement_edit", announcement_id=item.id)


@login_required
@staff_required
def panel_app_stats(request: HttpRequest) -> HttpResponse:
    """Kurulum / canlı kullanıcı / premium özeti."""
    from .app_live_stats import ACTIVE_WINDOW, collect_app_live_stats

    stats = collect_app_live_stats()
    return render(
        request,
        "panel/app_stats.html",
        {
            "page_title": "Uygulama durumu",
            "stats": stats,
            "active_window_minutes": int(ACTIVE_WINDOW.total_seconds() // 60),
        },
    )


@login_required
@staff_required
def panel_users(request: HttpRequest) -> HttpResponse:
    q = (request.GET.get("q") or "").strip()
    scope = (request.GET.get("scope") or "all").strip().lower()
    if scope not in {"all", "guest", "account"}:
        scope = "all"
    users = AppUser.objects.all().order_by("-last_login_at", "-created_at")
    if scope == "guest":
        users = users.filter(is_anonymous=True)
    elif scope == "account":
        users = users.filter(is_anonymous=False)
    if q:
        from django.db.models import Q

        users = users.filter(
            Q(email__icontains=q)
            | Q(display_name__icontains=q)
            | Q(google_sub__icontains=q)
        )
    paginator = Paginator(users, 40)
    page = paginator.get_page(request.GET.get("page") or 1)
    guest_count = AppUser.objects.filter(is_anonymous=True).count()
    return render(
        request,
        "panel/users.html",
        {
            "page_title": "Kullanıcılar",
            "page_obj": page,
            "query": q,
            "scope": scope,
            "guest_count": guest_count,
        },
    )


@login_required
@staff_required
@require_POST
def panel_user_bulk_delete(request: HttpRequest) -> HttpResponse:
    """Seçili uygulama kullanıcılarını toplu sil."""
    raw_ids = request.POST.getlist("ids")
    ids: list[int] = []
    for raw in raw_ids:
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    next_q = (request.POST.get("return_q") or "").strip()
    next_scope = (request.POST.get("return_scope") or "all").strip()
    url = reverse("panel_users")
    params = []
    if next_q:
        params.append(f"q={next_q}")
    if next_scope and next_scope != "all":
        params.append(f"scope={next_scope}")
    if params:
        url = f"{url}?{'&'.join(params)}"

    if not ids:
        messages.warning(request, "Silmek için en az bir kullanıcı seçin.")
        return redirect(url)

    qs = AppUser.objects.filter(pk__in=ids)
    count = qs.count()
    if count:
        qs.delete()
        messages.success(request, f"{count} kullanıcı silindi.")
    else:
        messages.warning(request, "Seçilen kullanıcılar bulunamadı.")
    return redirect(url)


@login_required
@staff_required
@require_POST
def panel_user_purge_guests(request: HttpRequest) -> HttpResponse:
    """Tüm misafir (anonim) AppUser kayıtlarını sil."""
    qs = AppUser.objects.filter(is_anonymous=True)
    count = qs.count()
    if count:
        qs.delete()
        messages.success(request, f"{count} misafir kullanıcı silindi.")
    else:
        messages.info(request, "Silinecek misafir kullanıcı yok.")
    return redirect("panel_users")


@login_required
@staff_required
@require_POST
def panel_user_grant_premium(request: HttpRequest, user_id: int) -> HttpResponse:
    from django.utils.dateparse import parse_datetime

    user = get_object_or_404(AppUser, pk=user_id)
    note = (request.POST.get("grant_note") or "").strip()
    expiry_raw = (request.POST.get("premium_expires_at") or "").strip()
    expires_at = parse_datetime(expiry_raw) if expiry_raw else None
    user.grant_free_premium(expires_at=expires_at, note=note)
    messages.success(
        request,
        f"{user.display_name or user.email} kullanıcısına premium tanımlandı.",
    )
    next_q = (request.POST.get("return_q") or "").strip()
    url = reverse("panel_users")
    if next_q:
        url = f"{url}?q={next_q}"
    return redirect(url)


@login_required
@staff_required
@require_POST
def panel_user_revoke_premium(request: HttpRequest, user_id: int) -> HttpResponse:
    user = get_object_or_404(AppUser, pk=user_id)
    label = user.display_name or user.email
    user.revoke_free_premium()
    messages.success(request, f"{label} kullanıcısının premiumu kaldırıldı.")
    next_q = (request.POST.get("return_q") or "").strip()
    url = reverse("panel_users")
    if next_q:
        url = f"{url}?q={next_q}"
    return redirect(url)


def _parse_panel_datetime(raw: str):
    from django.utils.dateparse import parse_datetime

    value = (raw or "").strip()
    if not value:
        return None
    # datetime-local → "2026-08-20T14:30"
    if "T" in value and len(value) == 16:
        value = f"{value}:00"
    return parse_datetime(value)


def _promo_from_post(request: HttpRequest, item: PromoCode | None) -> PromoCode:
    obj = item or PromoCode()
    obj.code = normalize_promo_code(request.POST.get("code") or "")
    obj.title = (request.POST.get("title") or "").strip()[:120]
    try:
        obj.max_redemptions = max(1, int(request.POST.get("max_redemptions") or 1))
    except (TypeError, ValueError):
        obj.max_redemptions = 1
    try:
        obj.premium_duration_days = max(
            1, int(request.POST.get("premium_duration_days") or 1)
        )
    except (TypeError, ValueError):
        obj.premium_duration_days = 1
    obj.valid_from = _parse_panel_datetime(request.POST.get("valid_from") or "")
    obj.valid_until = _parse_panel_datetime(request.POST.get("valid_until") or "")
    obj.is_active = request.POST.get("is_active") == "on"
    return obj


@login_required
@staff_required
def panel_promo_list(request: HttpRequest) -> HttpResponse:
    items = (
        PromoCode.objects.annotate(used_count=Count("redemptions"))
        .order_by("-created_at")
    )
    return render(
        request,
        "panel/promo_codes.html",
        {
            "page_title": "Promosyon kodları",
            "promos": items,
        },
    )


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_promo_edit(
    request: HttpRequest, promo_id: int | None = None
) -> HttpResponse:
    item = get_object_or_404(PromoCode, pk=promo_id) if promo_id else None
    if request.method == "POST":
        obj = _promo_from_post(request, item)
        if not obj.code:
            messages.error(request, "Kod gerekli.")
            item = obj
        elif not obj.valid_until:
            messages.error(request, "Geçerlilik bitişi gerekli.")
            item = obj
        elif (
            PromoCode.objects.filter(code=obj.code)
            .exclude(pk=obj.pk or 0)
            .exists()
        ):
            messages.error(request, "Bu kod zaten kayıtlı.")
            item = obj
        else:
            try:
                obj.save()
            except Exception as exc:  # noqa: BLE001
                messages.error(request, f"Kaydedilemedi: {exc}")
                item = obj
            else:
                messages.success(request, f"{obj.code} kaydedildi.")
                return redirect("panel_promo_list")

    return render(
        request,
        "panel/promo_code_form.html",
        {
            "page_title": "Promosyon düzenle" if promo_id else "Yeni promosyon kodu",
            "promo": item,
        },
    )


@login_required
@staff_required
@require_POST
def panel_promo_delete(request: HttpRequest, promo_id: int) -> HttpResponse:
    item = get_object_or_404(PromoCode, pk=promo_id)
    code = item.code
    item.delete()
    messages.success(request, f"{code} silindi.")
    return redirect("panel_promo_list")


@login_required
@staff_required
@require_POST
def panel_promo_toggle(request: HttpRequest, promo_id: int) -> HttpResponse:
    item = get_object_or_404(PromoCode, pk=promo_id)
    item.is_active = not item.is_active
    item.save(update_fields=["is_active", "updated_at"])
    state = "aktif" if item.is_active else "pasif"
    messages.success(request, f"{item.code} artık {state}.")
    return redirect("panel_promo_list")


@login_required
@staff_required
def panel_exam_type_list(request: HttpRequest) -> HttpResponse:
    items = ExamType.objects.all()
    return render(
        request,
        "panel/exam_types.html",
        {
            "page_title": "Sınav tipleri",
            "exam_types": items,
        },
    )


def _exam_type_from_post(request: HttpRequest, item: ExamType | None) -> ExamType:
    from datetime import date as date_cls
    from django.utils.text import slugify
    from .models import EXAM_ICON_CHOICES, KPSS_TYPE_CHOICES

    name = (request.POST.get("name") or "").strip()
    slug = (request.POST.get("slug") or "").strip()
    if not slug:
        slug = slugify(name, allow_unicode=False) or "sinav"
    short_name = (request.POST.get("short_name") or "").strip()
    description = (request.POST.get("description") or "").strip()
    raw_date = (request.POST.get("exam_date") or "").strip()
    exam_date = None
    if raw_date:
        try:
            exam_date = date_cls.fromisoformat(raw_date)
        except ValueError:
            exam_date = None
    content_type = (request.POST.get("content_type") or "lisans").strip()
    icon_key = (request.POST.get("icon_key") or "school").strip()
    try:
        sort_order = int(request.POST.get("sort_order") or 0)
    except ValueError:
        sort_order = 0
    yearly_repeat = request.POST.get("yearly_repeat") == "on"
    even_years_only = request.POST.get("even_years_only") == "on"
    is_active = request.POST.get("is_active") == "on"

    valid_content = {c[0] for c in KPSS_TYPE_CHOICES}
    valid_icons = {c[0] for c in EXAM_ICON_CHOICES}
    if content_type not in valid_content:
        content_type = "lisans"
    if icon_key not in valid_icons:
        icon_key = "school"

    obj = item or ExamType()
    obj.name = name
    obj.slug = slug
    obj.short_name = short_name
    obj.description = description
    obj.exam_date = exam_date
    obj.content_type = content_type
    obj.icon_key = icon_key
    obj.sort_order = sort_order
    obj.yearly_repeat = yearly_repeat
    obj.even_years_only = even_years_only
    obj.is_active = is_active
    return obj


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_exam_type_edit(
    request: HttpRequest, exam_id: int | None = None
) -> HttpResponse:
    from .models import EXAM_ICON_CHOICES, KPSS_TYPE_CHOICES

    item = get_object_or_404(ExamType, pk=exam_id) if exam_id else None
    if request.method == "POST":
        obj = _exam_type_from_post(request, item)
        if not obj.name:
            messages.error(request, "Sınav adı gerekli.")
            item = obj
        elif not obj.exam_date:
            messages.error(request, "Sınav tarihi gerekli.")
            item = obj
        else:
            try:
                obj.save()
            except Exception as exc:  # noqa: BLE001
                messages.error(request, f"Kaydedilemedi: {exc}")
                item = obj
            else:
                messages.success(request, f"{obj.name} kaydedildi.")
                return redirect("panel_exam_type_list")

    return render(
        request,
        "panel/exam_type_form.html",
        {
            "page_title": "Sınav düzenle" if exam_id else "Yeni sınav tipi",
            "exam": item,
            "content_types": KPSS_TYPE_CHOICES,
            "icon_choices": EXAM_ICON_CHOICES,
        },
    )


@login_required
@staff_required
@require_POST
def panel_exam_type_delete(request: HttpRequest, exam_id: int) -> HttpResponse:
    item = get_object_or_404(ExamType, pk=exam_id)
    label = item.name
    item.delete()
    messages.success(request, f"{label} silindi.")
    return redirect("panel_exam_type_list")


@login_required
@staff_required
def panel_exam_distribution_list(request: HttpRequest) -> HttpResponse:
    exam_type_id = request.GET.get("exam_type")
    items = ExamDistributionTemplate.objects.select_related(
        "exam_type", "subject", "topic"
    )
    if exam_type_id:
        items = items.filter(exam_type_id=exam_type_id)
    return render(
        request,
        "panel/exam_distribution_templates.html",
        {
            "page_title": "Deneme dağılım şablonu",
            "templates": items,
            "exam_types": ExamType.objects.filter(is_active=True),
            "selected_exam_type_id": int(exam_type_id) if exam_type_id else None,
        },
    )


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_exam_distribution_edit(
    request: HttpRequest, template_id: int | None = None
) -> HttpResponse:
    item = (
        get_object_or_404(ExamDistributionTemplate, pk=template_id)
        if template_id
        else None
    )
    if request.method == "POST":
        try:
            exam_type_id = int(request.POST.get("exam_type") or 0)
            subject_id = int(request.POST.get("subject") or 0)
            topic_raw = (request.POST.get("topic") or "").strip()
            topic_id = int(topic_raw) if topic_raw else None
            question_count = int(request.POST.get("question_count") or 0)
        except ValueError:
            messages.error(request, "Geçersiz form alanı.")
        else:
            obj = item or ExamDistributionTemplate()
            obj.exam_type_id = exam_type_id
            obj.subject_id = subject_id
            obj.topic_id = topic_id
            obj.question_count = max(1, question_count)
            try:
                obj.full_clean()
                obj.save()
                messages.success(request, "Şablon kaydedildi.")
                return redirect("panel_exam_distribution_list")
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))

    return render(
        request,
        "panel/exam_distribution_template_form.html",
        {
            "page_title": "Dağılım şablonu",
            "template": item,
            "exam_types": ExamType.objects.filter(is_active=True),
            "subjects": Subject.objects.filter(is_active=True).kpss_bank(),
            "topics": Topic.objects.filter(
                is_active=True, subject__content_bank=Subject.BANK_KPSS
            ).select_related("subject"),
        },
    )


@login_required
@staff_required
@require_POST
def panel_exam_distribution_delete(
    request: HttpRequest, template_id: int
) -> HttpResponse:
    item = get_object_or_404(ExamDistributionTemplate, pk=template_id)
    item.delete()
    messages.success(request, "Şablon silindi.")
    return redirect("panel_exam_distribution_list")


@login_required
@staff_required
def panel_exam_pack_list(request: HttpRequest) -> HttpResponse:
    items = ExamPack.objects.select_related("exam_type", "subject").prefetch_related(
        "exams"
    )
    return render(
        request,
        "panel/exam_packs.html",
        {
            "page_title": "Deneme paketleri",
            "packs": items,
        },
    )


def _exam_pack_from_post(request: HttpRequest, item: ExamPack | None) -> ExamPack:
    from .exam_pack_generator import new_pack_public_id

    obj = item or ExamPack()
    if not item:
        obj.public_id = new_pack_public_id(request.POST.get("title") or "pack")

    obj.title = (request.POST.get("title") or "").strip()
    obj.description = (request.POST.get("description") or "").strip()
    obj.pack_kind = (request.POST.get("pack_kind") or ExamPack.PACK_KIND_BRANCH).strip()
    try:
        obj.exam_type_id = int(request.POST.get("exam_type") or 0)
    except ValueError:
        obj.exam_type_id = None
    subject_raw = (request.POST.get("subject") or "").strip()
    obj.subject_id = int(subject_raw) if subject_raw else None
    try:
        obj.exam_count = max(1, int(request.POST.get("exam_count") or 1))
    except ValueError:
        obj.exam_count = 1
    try:
        obj.time_limit_minutes = max(1, int(request.POST.get("time_limit_minutes") or 130))
    except ValueError:
        obj.time_limit_minutes = 130
    obj.price_display = (request.POST.get("price_display") or "").strip()
    obj.play_product_id = (request.POST.get("play_product_id") or "").strip()
    try:
        obj.sort_order = int(request.POST.get("sort_order") or 0)
    except ValueError:
        obj.sort_order = 0
    obj.is_published = request.POST.get("is_published") == "on"

    if obj.pack_kind == ExamPack.PACK_KIND_FULL:
        obj.subject_id = None

    return obj


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_exam_pack_edit(
    request: HttpRequest, pack_id: int | None = None
) -> HttpResponse:
    item = get_object_or_404(ExamPack, pk=pack_id) if pack_id else None
    if request.method == "POST":
        action = (request.POST.get("action") or "save").strip()
        if action == "generate":
            pack = get_object_or_404(ExamPack, pk=pack_id)
            from .exam_pack_generator import ExamPackGeneratorError, generate_pack_exams

            replace = request.POST.get("replace_existing") == "on"
            try:
                created = generate_pack_exams(pack, replace=replace)
                messages.success(
                    request,
                    f"{len(created)} deneme üretildi.",
                )
            except ExamPackGeneratorError as exc:
                messages.error(request, str(exc))
            return redirect("panel_exam_pack_edit", pack_id=pack.id)

        obj = _exam_pack_from_post(request, item)
        if not obj.title:
            messages.error(request, "Paket başlığı gerekli.")
        elif not obj.exam_type_id:
            messages.error(request, "Sınav tipi seçin.")
        else:
            try:
                obj.full_clean()
                obj.save()
                messages.success(request, "Paket kaydedildi.")
                return redirect("panel_exam_pack_edit", pack_id=obj.id)
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
        item = obj

    return render(
        request,
        "panel/exam_pack_form.html",
        {
            "page_title": "Deneme paketi",
            "pack": item,
            "exam_types": ExamType.objects.filter(is_active=True),
            "subjects": Subject.objects.filter(is_active=True).kpss_bank(),
            "exams": item.exams.order_by("index") if item else [],
        },
    )


@login_required
@staff_required
@require_POST
def panel_exam_pack_toggle(request: HttpRequest, pack_id: int) -> HttpResponse:
    item = get_object_or_404(ExamPack, pk=pack_id)
    item.is_published = not item.is_published
    item.save(update_fields=["is_published", "updated_at"])
    if item.is_published:
        messages.success(
            request,
            f"“{item.title}” aktif — Dersler vitrininde görünür.",
        )
    else:
        messages.success(
            request,
            f"“{item.title}” pasif — Dersler vitrininden çıktı.",
        )
    return redirect("panel_exam_pack_list")


@login_required
@staff_required
@require_POST
def panel_exam_pack_delete(request: HttpRequest, pack_id: int) -> HttpResponse:
    item = get_object_or_404(ExamPack, pk=pack_id)
    label = item.title
    item.delete()
    messages.success(request, f"{label} silindi.")
    return redirect("panel_exam_pack_list")


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_mobile_ui(request: HttpRequest) -> HttpResponse:
    cfg = get_mobile_ui_config()
    if request.method == "POST":
        cfg.wrong_notebook_bubble_enabled = (
            request.POST.get("wrong_notebook_bubble_enabled") == "on"
        )
        label = request.POST.get("wrong_notebook_bubble_label", "").strip()
        if label:
            cfg.wrong_notebook_bubble_label = label[:48]
        cfg.banner_ads_enabled = (
            request.POST.get("banner_ads_enabled") == "on"
        )
        cfg.recommended_app_version = (
            request.POST.get("recommended_app_version", "").strip()[:32]
        )
        modules: dict[str, bool] = {}
        for db_key, _, _, _ in cfg.STUDIO_MODULE_DEFS:
            modules[db_key] = request.POST.get(f"studio_{db_key}") == "on"
        cfg.studio_modules = modules
        cfg.save()
        messages.success(request, "Mobil arayüz ayarları kaydedildi.")
        return redirect("panel_mobile_ui")

    return render(
        request,
        "panel/mobile_ui.html",
        {
            "config": cfg,
            "page_title": "Mobil arayüz",
            "studio_rows": [
                {
                    "db_key": db_key,
                    "api_key": api_key,
                    "label": label,
                    "section": section,
                    "enabled": cfg.is_studio_module_enabled(db_key),
                }
                for db_key, api_key, label, section in cfg.STUDIO_MODULE_DEFS
            ],
        },
    )


@login_required
@staff_required
@require_http_methods(["GET", "POST"])
def panel_daily_mini_ranking(request: HttpRequest) -> HttpResponse:
    from .daily_mini_exam import VALID_KPSS_TYPES
    from .daily_mini_ranking import finalize_period, get_ranking_campaign
    from .models import DailyMiniRankingCampaign, DailyMiniRankingWinner

    cfg = get_ranking_campaign()
    if request.method == "POST":
        action = (request.POST.get("action") or "save").strip()
        if action == "save":
            cfg.weekly_enabled = request.POST.get("weekly_enabled") == "on"
            cfg.monthly_enabled = request.POST.get("monthly_enabled") == "on"
            cfg.rewards_visible = request.POST.get("rewards_visible") == "on"
            cfg.save()
            messages.success(request, "Mini deneme ödül ayarları kaydedildi.")
        elif action in ("finalize_weekly", "finalize_monthly"):
            # Mini deneme ürün olarak sınav tipine bölünmez; panel tek düğme.
            # Depoda hâlâ kpss_type alanları varsa hepsini içeride tarar (--all-kpss).
            period = "weekly" if action == "finalize_weekly" else "monthly"
            created: list = []
            for kpss_type in VALID_KPSS_TYPES:
                created.extend(
                    finalize_period(period, kpss_type, send_push=True)
                )
            label = "Haftalık" if period == "weekly" else "Aylık"
            if created:
                messages.success(
                    request,
                    f"{label}: {len(created)} kazanan için premium tanımlandı.",
                )
            else:
                messages.warning(
                    request,
                    f"{label} finalize yapılmadı (dönem zaten işlenmiş veya ödül kapalı).",
                )
        return redirect("panel_daily_mini_ranking")

    winners = DailyMiniRankingWinner.objects.select_related("user").order_by(
        "-finalized_at"
    )[:60]
    return render(
        request,
        "panel/daily_mini_ranking.html",
        {
            "config": cfg,
            "winners": winners,
            "page_title": "Mini deneme ödülleri",
        },
    )
