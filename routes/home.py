import time
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
import upstream
from config import DEFAULT_HOST, HOME_CACHE_TTL
from cache_http import conditional_response
from helpers import normalize_banner_item, normalize_subject_item

router = APIRouter()

# How long the browser may serve the cached home payload, and the
# stale-while-revalidate window on top of that.
HOME_MAX_AGE = HOME_CACHE_TTL
HOME_SWR = 60


def _sections_from_ops(ops: list) -> list:
    sections = []
    for op in ops:
        op_type = op.get("type")
        title = op.get("title", "Featured")
        if op_type == "BANNER":
            items = [
                n for n in (
                    normalize_banner_item(i)
                    for i in op.get("banner", {}).get("items", []) or []
                ) if n
            ]
            sections.append({"section": "Banner", "type": "BANNER", "count": len(items), "items": items})
        elif op_type in ("SUBJECTS_MOVIE", "SUBJECTS_TV", "SUBJECTS_ANIMATION"):
            items = [
                n for n in (
                    normalize_subject_item(s)
                    for s in op.get("subjects", []) or []
                ) if n
            ]
            sections.append({"section": title, "type": op_type, "count": len(items), "items": items})
    return sections


@router.get("/home")
async def get_home(request: Request, host: str = DEFAULT_HOST):
    ops = await upstream.get_home_operating_list(host)
    payload = {"status": "success", "host": host, "sections": _sections_from_ops(ops)}
    return conditional_response(
        request, payload,
        max_age=HOME_MAX_AGE, swr=HOME_SWR,
        prefix="home",
        extra_headers={"Vary": "Accept-Encoding"},
    )


@router.get("/home/netflix")
async def get_home_netflix(request: Request, host: str = DEFAULT_HOST):
    """Netflix-shaped payload for the new homepage.

    Returns:
      {
        "hero": [{ ...banner item with backdrop, synopsis, slug, sid }],
        "rows": [
          { "id", "title", "type", "items": [{ slug, sid, name, poster_url, badge, rating }] }
        ],
        "top10": [ ...10 items... ],
        "generated_at"
      }

    Banners become the hero carousel. Each SUBJECTS_* row becomes a
    horizontal scroller. The first non-banner row of each type is
    duplicated into a "Top 10" list (just the first 10 items, numbered
    by the client). This shape means the client does zero shaping work
    on boot — it just renders.
    """
    ops = await upstream.get_home_operating_list(host)
    sections = _sections_from_ops(ops)

    hero = []
    rows = []
    top10: list = []
    seen_sids: set = set()

    for sec in sections:
        if sec["type"] == "BANNER":
            for it in sec["items"]:
                if it.get("subject_id") and it["subject_id"] not in seen_sids:
                    hero.append(it)
                    seen_sids.add(it["subject_id"])
            continue
        items = [
            it for it in sec["items"]
            if it.get("subject_id") and it["subject_id"] not in seen_sids
        ]
        if not items:
            continue
        for it in items:
            seen_sids.add(it["subject_id"])
        row_id = sec["section"].lower().replace(" ", "-").replace("&", "and")
        rows.append({
            "id": row_id,
            "title": sec["section"],
            "type": sec["type"],
            "items": items,
        })
        # First eligible row seeds the Top 10.
        if not top10:
            top10 = items[:10]

    payload = {
        "status": "success",
        "host": host,
        "generated_at": int(time.time()),
        "hero": hero[:13],
        "rows": rows,
        "top10": top10,
    }
    return conditional_response(
        request, payload,
        max_age=HOME_MAX_AGE, swr=HOME_SWR,
        prefix="nf",
        extra_headers={"Vary": "Accept-Encoding"},
    )


@router.get("/home/all")
async def get_home_aggregate(request: Request, dedupe: bool = True, host: str = DEFAULT_HOST):
    ops = await upstream.get_home_operating_list(host)
    items: list[dict] = []
    seen: set[str] = set()
    for op in ops:
        op_type = op.get("type")
        if op_type == "BANNER":
            for raw in op.get("banner", {}).get("items", []) or []:
                norm = normalize_banner_item(raw)
                if not norm or not norm.get("subject_id"):
                    continue
                if dedupe and norm["subject_id"] in seen:
                    continue
                seen.add(norm["subject_id"])
                items.append(norm)
        elif op_type in ("SUBJECTS_MOVIE", "SUBJECTS_TV", "SUBJECTS_ANIMATION"):
            for raw in op.get("subjects", []) or []:
                norm = normalize_subject_item(raw)
                if not norm or not norm.get("subject_id"):
                    continue
                if dedupe and norm["subject_id"] in seen:
                    continue
                seen.add(norm["subject_id"])
                items.append(norm)
    payload = {"count": len(items), "host": host, "items": items}
    return conditional_response(request, payload, max_age=HOME_MAX_AGE, swr=HOME_SWR, prefix="agg")


@router.get("/sections")
async def list_sections(request: Request, host: str = DEFAULT_HOST):
    ops = await upstream.get_home_operating_list(host)
    out = []
    for op in ops:
        op_type = op.get("type")
        title = op.get("title", "Featured")
        if op_type == "BANNER":
            count = len(op.get("banner", {}).get("items", []) or [])
        elif op_type in ("SUBJECTS_MOVIE", "SUBJECTS_TV", "SUBJECTS_ANIMATION"):
            count = len(op.get("subjects", []) or [])
        else:
            count = 0
        out.append({"section": title, "type": op_type, "count": count})
    payload = {"host": host, "sections": out}
    return conditional_response(request, payload, max_age=HOME_MAX_AGE, swr=HOME_SWR, prefix="secs")


@router.get("/browse/{section}")
async def browse_section(section: str, request: Request, page: int = 1, per_page: int = 24, host: str = DEFAULT_HOST):
    ops = await upstream.get_home_operating_list(host)
    matched: list[dict] = []
    matched_titles: set[str] = set()
    for op in ops:
        op_type = op.get("type")
        title = op.get("title", "")
        if section.lower() not in title.lower():
            continue
        if op_type not in ("SUBJECTS_MOVIE", "SUBJECTS_TV", "SUBJECTS_ANIMATION"):
            continue
        matched_titles.add(title)
        for raw in op.get("subjects", []) or []:
            item = normalize_subject_item(raw)
            if item and item.get("subject_id"):
                matched.append(item)
    if not matched:
        raise HTTPException(404, detail=f"No section matching: {section!r}. Try /sections.")
    start = (page - 1) * per_page
    payload = {
        "section": section,
        "host": host,
        "matched_titles": sorted(matched_titles),
        "page": page,
        "per_page": per_page,
        "total": len(matched),
        "items": matched[start:start + per_page],
    }
    return conditional_response(request, payload, max_age=HOME_MAX_AGE, swr=HOME_SWR, prefix="brw")
