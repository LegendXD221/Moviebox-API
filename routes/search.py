import asyncio
import hashlib
from fastapi import APIRouter, Query, Request
import upstream
from config import DEFAULT_HOST, DETAIL_CACHE_TTL, SEARCH_CACHE_TTL
from cache_http import conditional_response

router = APIRouter()


@router.get("/search")
async def search(q: str = Query(..., min_length=1), page: int = 1, host: str = DEFAULT_HOST,
                 request: Request = None):
    data = await upstream.search_upstream(q, page, host)
    inner = data.get("data", {}) or {}
    raw = inner.get("items") or inner.get("list") or []
    items = [
        {
            "name": sub.get("title"),
            "poster_url": (sub.get("cover") or {}).get("url"),
            "slug": sub.get("detailPath"),
            "subject_id": sub.get("subjectId"),
        }
        for sub in raw
    ]
    pager = inner.get("pager", {}) or {}
    total = pager.get("totalCount") or inner.get("total") or len(items)
    payload = {"query": q, "host": host, "page": page, "total": total, "items": items}
    # Short browser cache (45s) — search results change slowly — and a wide
    # stale-while-revalidate window so back-to-back searches don't refetch.
    return conditional_response(
        request, payload,
        max_age=45, swr=max(SEARCH_CACHE_TTL - 45, 30),
        prefix="srch",
    )


async def _enrich_suggestion(title: str, host: str) -> dict:
    try:
        data = await upstream.search_upstream(title, 1, host)
        inner = data.get("data", {}) or {}
        raw = inner.get("items") or inner.get("list") or []
        if raw:
            sub = raw[0]
            return {
                "title": sub.get("title") or title,
                "slug": sub.get("detailPath"),
                "subject_id": sub.get("subjectId"),
            }
    except Exception:
        pass
    return {"title": title, "slug": None, "subject_id": None}


@router.get("/search/suggest")
async def get_search_suggestions(
    request: Request,
    q: str = Query(..., min_length=1),
    enrich: bool = False,
    host: str = DEFAULT_HOST,
):
    data = await upstream.bff_request(
        "/subject/search-suggest", method="POST",
        payload={"keyword": q, "perPage": 10}, preferred_host=host,
    )
    inner = data.get("data", {}) or {}
    raw = inner.get("items") or inner.get("list") or []
    titles: list[str] = []
    for item in raw:
        title = (
            (item.get("subject") or {}).get("title")
            or item.get("word")
            or item.get("title")
            or item.get("keyword")
        )
        if title and title not in titles:
            titles.append(title)

    if enrich:
        suggestions = await asyncio.gather(*(_enrich_suggestion(t, host) for t in titles))
    else:
        suggestions = [{"title": t} for t in titles]

    payload = {"query": q, "host": host, "count": len(suggestions), "suggestions": suggestions}
    return conditional_response(request, payload, max_age=60, swr=120, prefix="sgst")


@router.get("/detail/{slug}")
async def get_movie_detail(slug: str, request: Request, host: str = DEFAULT_HOST):
    data = await upstream.get_detail(slug, host)
    return conditional_response(
        request, data,
        max_age=DETAIL_CACHE_TTL, swr=60,
        prefix="dt",
        extra_headers={"Vary": "Accept-Encoding"},
    )
