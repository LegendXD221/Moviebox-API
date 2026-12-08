"""Vercel Python serverless function entry point.

Vercel's @vercel/python runtime looks for an ASGI `app` object in files
under the `api/` directory. This file:

  1. Adds the project root to sys.path so `main`, `config`, `state`, etc.
     are importable.
  2. Sets SERVERLESS_MODE=1 so the lifespan skips the probe loop + warmup
     and creates the httpx client lazily.
  3. Re-exports the FastAPI app from main.py.

Deploy with:
  vercel          # from the project root

The vercel.json at the project root routes all non-static paths to this
function. Static HTML files (netflix.html, watch.html, etc.) are served
directly by Vercel's CDN.
"""
import os
import sys

# Add the project root (parent of api/) to the Python path so that
# `import main`, `import config`, etc. resolve to the project files.
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

# Force serverless mode: no probe loop, no warmup, lazy httpx client.
os.environ.setdefault("SERVERLESS_MODE", "1")
os.environ.setdefault("MOVIEBOX_BIND_HOST", "0.0.0.0")
# Vercel Hobby plan: 10 second max duration. Shrink the upstream timeout
# so we can return a clean 502 instead of a Vercel-imposed 504.
os.environ.setdefault("REQUEST_TIMEOUT", "9")
os.environ.setdefault("CONNECT_TIMEOUT", "5")
# Image cache must live under /tmp on serverless (only writable directory).
os.environ.setdefault("MOVIEBOX_IMG_CACHE_DIR", "/tmp/moviebox_img_cache")

from main import app  # noqa: E402
