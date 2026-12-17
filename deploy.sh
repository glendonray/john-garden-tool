#!/usr/bin/env bash
# Refresh the static data bundle for GitHub Pages.
#
# Usage:  ./deploy.sh [--commit]
#
# Steps:
#   1. (optional) prefetch plant data from USDA if the cache is missing
#   2. regenerate docs/data/ from the local cache
#   3. (with --commit) git add + commit the refreshed bundle
#
# Requires only Python 3 and git. No third-party dependencies.

set -euo pipefail

cd "$(dirname "$0")"

echo "==> Step 1: ensure plant data is cached"
if [ ! -f data/cache/catalog.json ]; then
  echo "    Cache missing — prefetching from USDA (one-time, ~2-4 min)..."
  python3 app.py --prefetch
else
  echo "    Cache found (skip prefetch)."
  echo "    To force a full re-download, run:  python3 app.py --prefetch"
fi

echo "==> Step 2: regenerate static bundle"
python3 generate_static.py

echo "==> Step 3: verify no PII in the bundle"
if grep -rq "Grass Lake\|49242\|11780" docs/ 2>/dev/null; then
  echo "    ERROR: possible personal information detected in docs/. Aborting."
  exit 1
fi
echo "    OK — no street address / ZIP in docs/."

if [ "${1:-}" = "--commit" ]; then
  echo "==> Step 4: commit the refreshed bundle"
  git add docs/data docs/index.html docs/static.js docs/style.css docs/.nojekyll generate_static.py config.json
  if git diff --cached --quiet; then
    echo "    No changes to commit (bundle is already up to date)."
  else
    git commit -m "Refresh static plant data bundle" || true
  fi
else
  echo "==> (not committing) — re-run with '--commit' to create a commit:"
  echo "      ./deploy.sh --commit"
fi

echo ""
echo "Done. Push to main and the GitHub Page will update automatically."
echo "If GitHub Pages is not yet enabled: Settings → Pages → Deploy from branch → main → /docs."
