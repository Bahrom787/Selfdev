#!/usr/bin/env bash
# Build the static web version of SelfDev into ./build/web.
# Usage: bash scripts/build_web.sh [base-url]   (default base url: /Selfdev/)
set -euo pipefail
BASE_URL="${1:-/Selfdev/}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

# Only the app's own files go into the web package (no data, tests or docs).
cp "$ROOT"/main.py "$ROOT"/ui.py "$ROOT"/storage.py "$ROOT"/web_store.py "$ROOT"/requirements.txt "$STAGE"/
cp -r "$ROOT"/pages "$STAGE"/pages
cp -r "$ROOT"/library "$STAGE"/library
cp -r "$ROOT"/assets "$STAGE"/assets
printf '[tool.flet]\nproduct = "SelfDev"\n' > "$STAGE"/pyproject.toml
find "$STAGE" -name __pycache__ -prune -exec rm -rf {} +

cd "$STAGE"
flet publish main.py \
  --distpath "$ROOT/build/web" \
  --app-name SelfDev \
  --app-short-name SelfDev \
  --app-description "Личный помощник: задачи, привычки, дневник и Pomodoro" \
  --base-url "$BASE_URL" \
  --route-url-strategy hash \
  --pwa-theme-color "#0F766E" \
  --pwa-background-color "#F7FAF9"
touch "$ROOT/build/web/.nojekyll"
echo "Built $ROOT/build/web"
