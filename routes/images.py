"""Image proxy with disk-backed caching.

Moviebox poster URLs live on a separate CDN and ship without permissive
CORS headers, which breaks canvas-based blur effects on the homepage hero.
They also don't send `Cache-Control`, so browsers re-fetch them on every
navigation. This proxy:

  1. Fetches the image once from upstream with a real User-Agent.
  2. Returns it with `Cache-Control: public, max-age=86400, immutable` so
     the browser caches it for a day.
  3. Optionally downsizes the image (Pillow) when the client passes
     `?w=200` — useful for thumbnail rows where the full 600×900 poster is
     a 5× waste of bandwidth.
  4. Writes the bytes to a small on-disk LRU under /tmp so repeated
     requests don't re-hit upstream at all.

The cache is bounded to ~256 MB; on overflow it evicts the oldest files.
"""
import os
import time
import hashlib
import asyncio
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import Response
import httpx
import state

router = APIRouter()

CACHE_DIR = Path(os.environ.get("MOVIEBOX_IMG_CACHE_DIR", "/tmp/moviebox_img_cache"))
CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_MAX_BYTES = int(os.environ.get("MOVIEBOX_IMG_CACHE_MAX_MB", "256")) * 1024 * 1024
IMG_FETCH_TIMEOUT = float(os.environ.get("MOVIEBOX_IMG_FETCH_TIMEOUT", "10"))

# In-process lock map so we don't fetch the same image twice concurrently.
_locks: dict[str, asyncio.Lock] = {}
_locks_guard = asyncio.Lock()


async def _get_lock(key: str) -> asyncio.Lock:
    async with _locks_guard:
        lock = _locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            _locks[key] = lock
        return lock


def _cache_path(key: str, ext: str) -> Path:
    return CACHE_DIR / f"{key}.{ext}"


def _evict_if_needed() -> None:
    try:
        files = [(f, f.stat()) for f in CACHE_DIR.iterdir() if f.is_file()]
        total = sum(s.st_size for _, s in files)
        if total <= CACHE_MAX_BYTES:
            return
        files.sort(key=lambda fs: fs[1].st_mtime)
        for f, s in files:
            if total <= CACHE_MAX_BYTES * 0.8:
                break
            try:
                f.unlink()
                total -= s.st_size
            except OSError:
                pass
    except Exception:
        pass


def _detect_ext(content_type: str, url: str) -> str:
    ct = (content_type or "").lower()
    if "webp" in ct or url.lower().endswith(".webp"):
        return "webp"
    if "png" in ct or url.lower().endswith(".png"):
        return "png"
    if "gif" in ct or url.lower().endswith(".gif"):
        return "gif"
    return "jpg"


@router.get("/api/img")
async def proxy_image(
    request: Request,
    url: str = Query(..., min_length=1),
    w: int | None = Query(None, ge=16, le=1024),
    h: int | None = Query(None, ge=16, le=1024),
):
    if not url.startswith("https://"):
        raise HTTPException(400, detail="Only https:// image URLs are proxied")

    # Cache key includes resize params so different sizes don't collide.
    raw_key = f"{url}|w={w or 0}|h={h or 0}"
    key = hashlib.md5(raw_key.encode("utf-8")).hexdigest()[:16]

    # Check disk cache first
    for ext in ("jpg", "webp", "png", "gif"):
        p = _cache_path(key, ext)
        if p.is_file():
            data = p.read_bytes()
            ctype = {
                "jpg": "image/jpeg",
                "webp": "image/webp",
                "png": "image/png",
                "gif": "image/gif",
            }[ext]
            return Response(
                content=data,
                media_type=ctype,
                headers={
                    "Cache-Control": "public, max-age=86400, immutable",
                    "X-Cache": "HIT-DISK",
                },
            )

    # Acquire per-key lock so concurrent requests for the same image
    # share a single upstream fetch.
    lock = await _get_lock(key)
    async with lock:
        # Re-check disk after acquiring the lock (another task may have
        # populated it).
        for ext in ("jpg", "webp", "png", "gif"):
            p = _cache_path(key, ext)
            if p.is_file():
                data = p.read_bytes()
                ctype = {"jpg": "image/jpeg", "webp": "image/webp",
                         "png": "image/png", "gif": "image/gif"}[ext]
                return Response(
                    content=data, media_type=ctype,
                    headers={"Cache-Control": "public, max-age=86400, immutable",
                             "X-Cache": "HIT-DISK"},
                )

        client = state.require_client()
        try:
            resp = await client.get(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
                    "Referer": "https://moviebox.ph/",
                },
                timeout=IMG_FETCH_TIMEOUT,
            )
        except Exception as e:
            raise HTTPException(502, detail=f"image fetch failed: {type(e).__name__}")
        if resp.status_code != 200:
            raise HTTPException(resp.status_code, detail=f"upstream image HTTP {resp.status_code}")
        raw_bytes = resp.content
        ext = _detect_ext(resp.headers.get("content-type", ""), url)

        # Optionally resize if Pillow is available.
        out_bytes = raw_bytes
        out_ext = ext
        if (w or h):
            try:
                from PIL import Image
                import io
                img = Image.open(io.BytesIO(raw_bytes))
                if img.mode not in ("RGB", "RGBA"):
                    img = img.convert("RGB")
                # Use LANCZOS for downscaling quality.
                target = (w or img.width, h or img.height)
                if target[0] < img.width or target[1] < img.height:
                    img = img.resize(target, Image.LANCZOS)
                buf = io.BytesIO()
                # Convert to JPEG for size savings unless original was PNG with alpha
                if img.mode == "RGBA":
                    img.save(buf, format="WEBP", quality=80, method=4)
                    out_ext = "webp"
                else:
                    img.save(buf, format="JPEG", quality=82, optimize=True)
                    out_ext = "jpg"
                out_bytes = buf.getvalue()
                ext = out_ext
            except ImportError:
                pass  # Pillow not installed — serve original
            except Exception:
                # If resize fails, fall back to original
                out_bytes = raw_bytes
                out_ext = ext

        # Persist to disk cache (best-effort).
        try:
            _cache_path(key, out_ext).write_bytes(out_bytes)
            _evict_if_needed()
        except Exception:
            pass

        ctype = {"jpg": "image/jpeg", "webp": "image/webp",
                 "png": "image/png", "gif": "image/gif"}.get(out_ext, "image/jpeg")
        return Response(
            content=out_bytes, media_type=ctype,
            headers={
                "Cache-Control": "public, max-age=86400, immutable",
                "X-Cache": "MISS",
            },
        )
