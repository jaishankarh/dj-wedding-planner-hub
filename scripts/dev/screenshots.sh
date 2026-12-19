#!/usr/bin/env bash
# Writes 390 px (phone) Playwright screenshots of named routes into a folder.
#
#   scripts/dev/screenshots.sh [--base-url URL] [out-dir] [route-name ...]
#
# out-dir defaults to .dev/screenshots (git-ignored). Route names come from
# web/e2e/routes.ts; with none given, every named route is captured. Uses a
# running scripts/dev/run.sh on WEB_PORT (default 5173) or starts one.
#
# --base-url photographs a deployed stack instead (e.g. https://staging.<domain>
# after Deploy branch to staging). It starts nothing, and skips routes that sign in
# or fake config.json: a deployed stack has no dev outbox.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

if [ "${1:-}" = "--base-url" ]; then
  [ -n "${2:-}" ] || { echo "usage: $0 [--base-url URL] [out-dir] [route ...]" >&2; exit 2; }
  export SCREENSHOT_BASE_URL="${2%/}"; shift 2
fi
OUT="${1:-$REPO/.dev/screenshots}"; shift || true
mkdir -p "$OUT"
export SCREENSHOT_DIR="$(cd "$OUT" && pwd)"
if [ "$#" -gt 0 ]; then export ROUTES="$(IFS=,; echo "$*")"; fi

npm --prefix "$REPO/web" run --silent screenshots
echo "screenshots written to $SCREENSHOT_DIR:"
ls -1 "$SCREENSHOT_DIR"
