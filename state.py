import asyncio
import httpx
from fastapi import HTTPException

# Shared async HTTP client (set up in main lifespan, or lazily on first
# request when SERVERLESS_MODE=1).
client: httpx.AsyncClient | None = None
_client_lock = asyncio.Lock()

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
    """Return the shared httpx client, creating it lazily if needed.

    On a dedicated host, the lifespan creates the client upfront. On
    serverless (Vercel, Cloudflare Pages Functions) the lifespan may not
    run or the container may be recycled between invocations, so we
    create the client on first request. The module-level `client` global
    is reused across invocations within the same warm instance.
    """
    if client is not None:
        return client
    # Lazy init — happens on the first request of each cold start.
    _create_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Server initializing, retry shortly")
    return client


def _create_client() -> None:
    """Create the shared httpx client with sensible defaults."""
    global client
    if client is not None:
        return
    # Import config lazily to avoid circular imports at module load.
    from config import (
        REQUEST_TIMEOUT, CONNECT_TIMEOUT,
        POOL_MAX_CONNECTIONS, POOL_MAX_KEEPALIVE, POOL_KEEPALIVE_EXPIRY,
    )
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(REQUEST_TIMEOUT, connect=CONNECT_TIMEOUT),
        limits=httpx.Limits(
            max_connections=POOL_MAX_CONNECTIONS,
            max_keepalive_connections=POOL_MAX_KEEPALIVE,
            keepalive_expiry=POOL_KEEPALIVE_EXPIRY,
        ),
        follow_redirects=True,
        http2=True,
    )


async def ensure_client_async() -> httpx.AsyncClient:
    """Async version that uses a lock to avoid double-init under concurrency."""
    if client is not None:
        return client
    async with _client_lock:
        if client is None:
            _create_client()
    return require_client()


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
