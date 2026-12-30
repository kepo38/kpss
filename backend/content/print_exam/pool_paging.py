"""Soru havuzu sayfalaması; süzgeçler sayfa değişince korunur."""

from __future__ import annotations

from django.core.paginator import Paginator

POOL_PAGE_SIZE = 100


def pool_page(request, qs) -> dict:
    page = Paginator(qs, POOL_PAGE_SIZE).get_page(request.GET.get("sayfa"))

    def href(number):
        params = request.GET.copy()
        params["sayfa"] = number
        return f"?{params.urlencode()}#havuz-sorular"

    return {
        "questions": list(page.object_list),
        "question_count": page.paginator.count,
        "pool_pager": page,
        "pool_prev": href(page.previous_page_number()) if page.has_previous() else "",
        "pool_next": href(page.next_page_number()) if page.has_next() else "",
    }
