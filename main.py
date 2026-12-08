import os
import asyncio
from pathlib import Path
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.middleware.gzip import GZipMiddleware

try:
    # Drop-in faster JSON for FastAPI responses.
    import orjson
    from fastapi.responses import ORJSONResponse as _DefaultResponse
    _HAS_ORJSON = True
except ImportError:
    _HAS_ORJSON = False
    _DefaultResponse = JSONResponse

import state
import providers
import upstream
from config import (
    API_VERSION, PORT, BIND_HOST, CORS_ORIGINS, REQUEST_TIMEOUT, CONNECT_TIMEOUT,
    POOL_MAX_CONNECTIONS, POOL_MAX_KEEPALIVE, POOL_KEEPALIVE_EXPIRY, WARMUP_AT_BOOT,
    SERVERLESS_MODE,
)
from routes import router


APP_PATH = Path(__file__).parent / "app.html"
NETFLIX_PATH = Path(__file__).parent / "netflix.html"
DASHBOARD_PATH = Path(__file__).parent / "api_dashboard.html"
WATCH_PATH = Path(__file__).parent / "watch.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if SERVERLESS_MODE:
        # On Vercel / Cloudflare Pages Functions / other serverless runtimes:
        # - No background probe loop (can't outlive the request)
        # - No warmup task (same reason)
        # - httpx client is created lazily by state.require_client() on the
        #   first real request, and reused for the life of the warm instance
        yield
        return

    # Dedicated host: big connection pool, keepalive long enough to actually
    # reuse sockets, HTTP/2 enabled for the upstream BFF (aoneroom supports h2).
    state.client = httpx.AsyncClient(
        timeout=httpx.Timeout(REQUEST_TIMEOUT, connect=CONNECT_TIMEOUT),
        limits=httpx.Limits(
            max_connections=POOL_MAX_CONNECTIONS,
            max_keepalive_connections=POOL_MAX_KEEPALIVE,
            keepalive_expiry=POOL_KEEPALIVE_EXPIRY,
        ),
        follow_redirects=True,
        http2=True,
    )
    state.probe_task = asyncio.create_task(providers.probe_loop())
    # Kick off token+domain+home warmup in the background so the first real
    # request from a browser doesn't eat the cold-start cost.
    warmup_task: asyncio.Task | None = None
    if WARMUP_AT_BOOT:
        warmup_task = asyncio.create_task(upstream.warmup())
    try:
        yield
    finally:
        if warmup_task is not None and not warmup_task.done():
            warmup_task.cancel()
            try:
                await warmup_task
            except (asyncio.CancelledError, Exception):
                pass
        if state.probe_task is not None:
            state.probe_task.cancel()
            try:
                await state.probe_task
            except asyncio.CancelledError:
                pass
        if state.client is not None:
            await state.client.aclose()
            state.client = None


app = FastAPI(
    title="MovieBox API Pro",
    description="Pure REST API for moviebox.ph with a stateless UI frontend.",
    version=API_VERSION,
    contact={"name": "Faisal", "url": "https://github.com/faisaljs"},
    license_info={
        "name": "MIT",
        "url": "https://github.com/faisaljs/Moviebox-API/blob/main/LICENSE",
    },
    lifespan=lifespan,
    default_response_class=_DefaultResponse if _HAS_ORJSON else JSONResponse,
)

# Compress every JSON payload over ~1KB. Most catalog/detail responses are 10-50KB
# and compress ~5x, which is the single biggest bandwidth win for the UI.
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def reject_cross_origin_mutations(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin:
            scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
            same_origin = f"{scheme}://{request.headers.get('host', request.url.netloc)}"
            if origin.rstrip("/") not in {same_origin.rstrip("/"), *CORS_ORIGINS}:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Cross-origin mutations are not allowed"},
                )
    return await call_next(request)


if CORS_ORIGINS:
    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "Authorization"],
    )

app.include_router(router)


def _serve_html(path: Path) -> HTMLResponse:
    if not path.is_file():
        return HTMLResponse(
            f"<h1>{path.name} not found in app directory</h1>",
            status_code=404,
        )
    # Allow the browser to cache the SPA shell for a day; it has a hashed
    # asset name in the URL when we change it, so staleness isn't a problem.
    return HTMLResponse(
        path.read_text(encoding="utf-8"),
        headers={"Cache-Control": "public, max-age=300"},
    )


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/app", response_class=HTMLResponse, include_in_schema=False)
async def netflix_ui():
    """New Netflix-style homepage (default since v3.1)."""
    return _serve_html(NETFLIX_PATH)


@app.get("/classic", response_class=HTMLResponse, include_in_schema=False)
@app.get("/classic/", response_class=HTMLResponse, include_in_schema=False)
async def app_ui():
    """Legacy single-page app (pre-Netflix UI)."""
    return _serve_html(APP_PATH)


@app.get("/watch", response_class=HTMLResponse, include_in_schema=False)
@app.get("/watch/", response_class=HTMLResponse, include_in_schema=False)
async def watch_ui():
    return _serve_html(WATCH_PATH)


@app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
async def dashboard_ui():
    return _serve_html(DASHBOARD_PATH)


if __name__ == "__main__":
    import uvicorn
    reload_flag = os.environ.get("RELOAD", "0") == "1"

    # uvloop is ~2-4x faster than the asyncio default loop on CPython for
    # I/O-bound workloads (which is exactly what an API proxy is). It's an
    # optional install — if it's missing we fall back silently.
    loop_options: dict = {}
    if not reload_flag:
        try:
            import uvloop  # noqa: F401
            loop_options["loop"] = "uvloop"
        except ImportError:
            pass

    uvicorn.run(
        "main:app",
        host=BIND_HOST,
        port=PORT,
        reload=reload_flag,
        **loop_options,
    )
