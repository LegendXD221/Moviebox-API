import asyncio
import httpx
from fastapi import HTTPException

# Shared async HTTP client (set up in main lifespan).
client: httpx.AsyncClient | None = None

# Per-host bearer token cache: { host: (token, fetched_at_monotonic) }
bearer_tokens: dict[str, tuple[str, float]] = {}
bearer_lock = asyncio.Lock()

# Player domain cache.
domain_cache: dict = {"value": None, "expires": 0.0}

# API response caches (bounded, TTL'd).
home_cache: dict = {}
stream_cache: dict = {}
detail_cache: dict = {}
search_cache: dict = {}
caption_cache: dict = {}

# Startup warmup status.
warmup_done: bool = False
warmup_lock = asyncio.Lock()

# Background probe loop task handle.
probe_task: asyncio.Task | None = None


def require_client() -> httpx.AsyncClient:
    if client is None:
        raise HTTPException(status_code=503, detail="Server initializing, retry shortly")
    return client


def _prune(cache: dict, ttl: float, max_size: int) -> None:
    """Drop expired entries; if still over max_size, drop the oldest by expiry."""
    import time
    now = time.time()
    if len(cache) > max_size:
        for k in [k for k, v in cache.items() if v[1] <= now]:
            cache.pop(k, None)
    if len(cache) > max_size:
        # evict the soonest-expiring entries
        for k, _ in sorted(cache.items(), key=lambda kv: kv[1][1])[: len(cache) - max_size]:
            cache.pop(k, None)
