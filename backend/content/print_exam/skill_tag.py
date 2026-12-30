"""İlkokul sorularında «Yeni nesil / beceri temelli» etiketi."""

from __future__ import annotations

from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from content.models import Question, Subject

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff)

FIELD = "tag_skill_based"
FILTER_PARAM = "etiket"
FILTER_VALUE = "beceri"


def skill_based_questions(qs):
    """Etiketli sorular; paket ve kurumsal seçim buradan okuyabilir."""
    return qs.filter(tag_skill_based=True)


def apply_skill_tag_post(post, question) -> None:
    # Alanı göndermeyen eski formlar kayıtlı etiketi silmesin.
    if post.get("skill_tag_present") == "1":
        question.tag_skill_based = post.get(FIELD) == "1"


def skill_tag_checked(request, question) -> bool:
    if request.method == "POST" and request.POST.get("skill_tag_present") == "1":
        return request.POST.get(FIELD) == "1"
    return bool(getattr(question, FIELD, False))


def _with_filter(href: str) -> str:
    sep = "" if href.endswith("?") else "&"
    return f"{href}{sep}{FILTER_PARAM}={FILTER_VALUE}"


def pool_skill_filter(request, qs, hrefs: dict, subjects, today: bool):
    """Havuz listesini etikete göre süzer; (qs, şablon bağlamı) döner."""
    active = request.GET.get(FILTER_PARAM) == FILTER_VALUE
    count = skill_based_questions(qs).count()
    here = hrefs["pool_today_href" if today else "pool_all_href"]
    ctx = {
        "skill_only": active,
        "skill_count": count,
        "skill_href": here if active else _with_filter(here),
    }
    if active:
        qs = skill_based_questions(qs)
        ctx.update({key: _with_filter(href) for key, href in hrefs.items()})
        for subject in subjects:
            subject.pool_href = _with_filter(subject.pool_href)
    return qs, ctx


@login_required
@staff_required
@require_POST
def panel_print_exam_skill_tag(request: HttpRequest, question_id: int) -> JsonResponse:
    question = get_object_or_404(
        Question,
        pk=question_id,
        topic__subject__content_bank__in=Subject.ILKOKUL_BANKS,
    )
    on = request.POST.get("on") == "1"
    # Yalnızca panel etiketi: mobil içerik sürümünü artırmamak için update.
    Question.objects.filter(pk=question.pk).update(tag_skill_based=on)
    return JsonResponse({"ok": True, "on": on})
