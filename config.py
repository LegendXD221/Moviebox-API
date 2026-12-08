import os
from env_loader import load_environment

load_environment()

API_VERSION = "3.2.0"

PORT = int(os.environ.get("PORT", "8000"))
# Serverless mode (Vercel, Cloudflare Pages Functions, etc.):
# - No background probe loop
# - No warmup task
# - httpx client created lazily per cold-start
# - Image cache forced to /tmp (only writable dir on serverless)
SERVERLESS_MODE = os.environ.get("SERVERLESS_MODE", "0") == "1"
BIND_HOST = os.environ.get("MOVIEBOX_BIND_HOST", "127.0.0.1")
REQUEST_TIMEOUT = float(os.environ.get("REQUEST_TIMEOUT", "20"))
CONNECT_TIMEOUT = float(os.environ.get("CONNECT_TIMEOUT", "8"))
DOMAIN_TTL = int(os.environ.get("DOMAIN_TTL", "600"))

# Cache TTLs (seconds). Tuned for the speed rewrite.
HOME_CACHE_TTL = int(os.environ.get("HOME_CACHE_TTL", "600"))
HOME_CACHE_MAX = int(os.environ.get("HOME_CACHE_MAX", "64"))
STREAM_CACHE_TTL = int(os.environ.get("STREAM_CACHE_TTL", "120"))
STREAM_CACHE_MAX = int(os.environ.get("STREAM_CACHE_MAX", "256"))
DETAIL_CACHE_TTL = int(os.environ.get("DETAIL_CACHE_TTL", "300"))
DETAIL_CACHE_MAX = int(os.environ.get("DETAIL_CACHE_MAX", "256"))
SEARCH_CACHE_TTL = int(os.environ.get("SEARCH_CACHE_TTL", "90"))
SEARCH_CACHE_MAX = int(os.environ.get("SEARCH_CACHE_MAX", "256"))
CAPTION_CACHE_TTL = int(os.environ.get("CAPTION_CACHE_TTL", "600"))
CAPTION_CACHE_MAX = int(os.environ.get("CAPTION_CACHE_MAX", "256"))

# Connection pool sizing — heavier than before for concurrent streaming + API.
POOL_MAX_CONNECTIONS = int(os.environ.get("POOL_MAX_CONNECTIONS", "200"))
POOL_MAX_KEEPALIVE = int(os.environ.get("POOL_MAX_KEEPALIVE", "50"))
POOL_KEEPALIVE_EXPIRY = float(os.environ.get("POOL_KEEPALIVE_EXPIRY", "60"))

# Proxy stream chunk size (bytes). 1MB keeps latency low and CPU cheap.
PROXY_CHUNK_SIZE = int(os.environ.get("PROXY_CHUNK_SIZE", str(1024 * 1024)))

# Warmup at boot: prefetch token + player domain in the background.
WARMUP_AT_BOOT = os.environ.get("WARMUP_AT_BOOT", "1") == "1"
CORS_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.environ.get("CORS_ORIGINS", "").split(",")
    if origin.strip() and origin.strip() != "*"
]

TAB_MOVIES = int(os.environ.get("TAB_MOVIES", "2"))
TAB_TV = int(os.environ.get("TAB_TV", "5"))
TAB_ANIMATION = int(os.environ.get("TAB_ANIMATION", "8"))

DEFAULT_HOST = os.environ.get("MOVIEBOX_HOST", "moviebox.ph")
KNOWN_HOSTS = [
    h.strip() for h in os.environ.get(
        "MOVIEBOX_HOSTS",
        "moviebox.ph,movie-box.co,movieboxonline.net,movieboxhd.net,123moviesfree.club,sflix.film,netnaija.film",
    ).split(",") if h.strip()
]

PROVIDER_PROBE_INTERVAL = int(os.environ.get("PROVIDER_PROBE_INTERVAL", "30"))
PROVIDER_PROBE_TIMEOUT = float(os.environ.get("PROVIDER_PROBE_TIMEOUT", "6"))
PROVIDER_PROBE_CONCURRENCY = int(os.environ.get("PROVIDER_PROBE_CONCURRENCY", "3"))
CIRCUIT_BREAKER_THRESHOLD = int(os.environ.get("CIRCUIT_BREAKER_THRESHOLD", "3"))
CIRCUIT_BREAKER_SECONDS = int(os.environ.get("CIRCUIT_BREAKER_SECONDS", "60"))
RETRY_BACKOFF = float(os.environ.get("RETRY_BACKOFF", "0.5"))

API_BASE = "https://h5-api.aoneroom.com/wefeed-h5api-bff"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Referer": "https://moviebox.ph/",
    "Origin": "https://moviebox.ph",
    "X-Client-Info": '{"timezone":"Asia/Dhaka"}',
    "X-Request-Lang": "en",
    "Accept": "application/json",
    "Content-Type": "application/json",
    "sec-ch-ua": '"Chromium";v="148", "Google Chrome";v="148", "Not/A)Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "cross-site",
}

PLAYER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "X-Client-Info": '{"timezone":"Asia/Dhaka"}',
    "X-Source": "",
    "sec-ch-ua": '"Chromium";v="148", "Google Chrome";v="148", "Not/A)Brand";v="99"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"Windows"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}

CATALOG_SECTIONS = {
    "movies": ["movie", "cinema", "nollywood", "bollywood", "hollywood", "south indian"],
    "tv-series": ["series", "tv", "show", "drama"],
    "animation": ["anime", "animation"],
}

TAB_PAYLOAD_VARIANTS = {
    "baseline":       {"filter": {"sort": "RECOMMEND", "genre": "ALL", "country": "ALL", "year": "ALL", "language": "ALL"}},
    "no_filter":      None,
    "empty_filter":   {"filter": {}},
    "sort_only":      {"filter": {"sort": "RECOMMEND"}},
    "sort_newest":    {"filter": {"sort": "NEWEST", "genre": "ALL", "country": "ALL", "year": "ALL", "language": "ALL"}},
    "sort_hot":       {"filter": {"sort": "HOT", "genre": "ALL", "country": "ALL", "year": "ALL", "language": "ALL"}},
    "sort_rating":    {"filter": {"sort": "RATING", "genre": "ALL", "country": "ALL", "year": "ALL", "language": "ALL"}},
    "type_movie":     {"filter": {"sort": "RECOMMEND", "genre": "ALL", "country": "ALL", "year": "ALL", "language": "ALL", "type": "MOVIE"}},
    "type_series":    {"filter": {"sort": "RECOMMEND", "genre": "ALL", "country": "ALL", "year": "ALL", "language": "ALL", "type": "TV_SERIES"}},
}