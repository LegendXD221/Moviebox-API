"""ETag + stale-while-revalidate helpers.

These wrap FastAPI route returns with conditional-request handling so
browsers can revalidate a cached response with `If-None-Match` and get
back a 304 Not Modified when nothing changed — saving bandwidth and
skipping JSON serialization on cache hits.

The pattern:
  1. Compute a stable hash of the payload (or use an upstream-supplied
     version token like the home feed's `operatingList` shape).
  2. Set `ETag` + `Cache-Control: max-age=N, stale-while-revalidate=M`.
  3. If the request's `If-None-Match` matches, return 304 immediately.

The `stale-while-revalidate` directive lets the browser serve the stale
copy from cache and fetch a fresh one in the background — so the page
paints instantly on revisit even when the cache has expired.
"""
import hashlib
import json
import time
from typing import Any
from fastapi import Request, Response
from fastapi.responses import JSONResponse


def _canonical(payload: Any) -> str:
    """Stable JSON string for hashing. Key order is sorted, separators tight."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def make_etag(payload: Any, prefix: str = "mb") -> str:
    """Compute a weak ETag from the payload's canonical JSON."""
    h = hashlib.md5(_canonical(payload).encode("utf-8")).hexdigest()
    return f'W/"{prefix}-{h}"'


def conditional_response(
    request: Request,
    payload: Any,
    *,
    max_age: int,
    swr: int,
    prefix: str = "mb",
    extra_headers: dict | None = None,
) -> Response:
    """Return a JSON response with ETag + Cache-Control, or 304 if unchanged.

    `max_age` is the freshness lifetime in seconds. `swr` is the
    stale-while-revalidate window — the browser may serve the stale
    response for up to `swr` seconds after `max_age` expires while it
    fetches a fresh one in the background.
    """
    etag = make_etag(payload, prefix=prefix)
    inm = request.headers.get("if-none-match", "")
    if etag in inm or "*" in inm:
        # 304 must echo the ETag and Cache-Control so the browser updates
        # its stored response's metadata.
        headers = {
            "ETag": etag,
            "Cache-Control": f"public, max-age={max_age}, stale-while-revalidate={swr}",
        }
        if extra_headers:
            headers.update(extra_headers)
        return Response(status_code=304, headers=headers)

    headers = {
        "ETag": etag,
        "Cache-Control": f"public, max-age={max_age}, stale-while-revalidate={swr}",
    }
    if extra_headers:
        headers.update(extra_headers)
    return JSONResponse(content=payload, headers=headers)
