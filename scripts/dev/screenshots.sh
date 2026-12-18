#!/usr/bin/env bash
# Writes 390 px (phone) Playwright screenshots of named routes into a folder.
#
#   scripts/dev/screenshots.sh [out-dir] [route-name ...]
#
# out-dir defaults to .dev/screenshots (git-ignored). Route names come from
# web/e2e/routes.ts; with none given, every named route is captured. Uses a
# running scripts/dev/run.sh on WEB_PORT (default 5173) or starts one.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

OUT="${1:-$REPO/.dev/screenshots}"; shift || true
mkdir -p "$OUT"
export SCREENSHOT_DIR="$(cd "$OUT" && pwd)"
if [ "$#" -gt 0 ]; then export ROUTES="$(IFS=,; echo "$*")"; fi

npm --prefix "$REPO/web" run --silent screenshots
echo "screenshots written to $SCREENSHOT_DIR:"
ls -1 "$SCREENSHOT_DIR"
