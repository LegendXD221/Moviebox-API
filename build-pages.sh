#!/usr/bin/env bash
# Build script for Cloudflare Pages.
#
# Cloudflare Pages deploys static assets only. This script copies the
# HTML files + _redirects + _headers into a clean dist/ directory so
# Pages can deploy them without picking up Python source files.
#
# In your Cloudflare Pages project settings:
#   Build command:    bash build-pages.sh
#   Output directory: dist
#
# To point the HTML at an API hosted elsewhere (e.g. Vercel), set the
# MB_API_BASE environment variable in Pages → Settings → Environment
# Variables before building. The build script injects it into each HTML
# file's <meta name="mb-api-base"> tag.
set -euo pipefail

cd "$(dirname "$0")"
DIST="dist"
API_BASE="${MB_API_BASE:-}"

echo "[build-pages] preparing $DIST/"
rm -rf "$DIST"
mkdir -p "$DIST"

# Copy static HTML + Cloudflare config files
cp *.html "$DIST/"
cp _redirects _headers "$DIST/" 2>/dev/null || true

# If MB_API_BASE is set, inject it as a meta tag in each HTML file
# so the JS bootstrap picks it up at runtime.
if [ -n "$API_BASE" ]; then
  echo "[build-pages] injecting MB_API_BASE=$API_BASE into HTML files"
  for f in "$DIST"/*.html; do
    # Insert the meta tag right after <head>
    sed -i "s|<head>|<head>\n    <meta name=\"mb-api-base\" content=\"$API_BASE\">|" "$f"
  done
fi

echo "[build-pages] done. $(ls "$DIST" | wc -l) files in $DIST/"
