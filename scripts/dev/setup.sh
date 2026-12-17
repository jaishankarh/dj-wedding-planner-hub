#!/usr/bin/env bash
# Installs everything a cloud dev session needs (ADR-020). Safe to run again.
# The Claude Code cloud environment runs and caches this; .devcontainer uses it too.
#
#   PostgreSQL 16, uv, the API's Python dependencies, the web app's Node
#   dependencies (once web/ exists) and Playwright with Chromium.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

SUDO=""; [ "$(id -u)" = "0" ] || SUDO="sudo"
PLAYWRIGHT_VERSION="${PLAYWRIGHT_VERSION:-1.66.0}"  # only before web/ exists; web/package.json pins it

if [ ! -x /usr/lib/postgresql/16/bin/pg_ctl ]; then
  echo "setup: installing PostgreSQL 16"
  $SUDO apt-get update -qq
  DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq postgresql-16 >/dev/null
fi

if [ -z "$UV" ]; then
  echo "setup: installing uv"
  python3 -m pip install --quiet --user uv 2>/dev/null \
    || python3 -m pip install --quiet --user --break-system-packages uv
  UV="$(command -v uv)"
fi

echo "setup: Python dependencies (api/)"
"$UV" sync --project "$REPO/api" --frozen --quiet

if [ -f "$REPO/web/package.json" ]; then
  echo "setup: Node dependencies (web/)"
  if [ -f "$REPO/web/package-lock.json" ]; then npm --prefix "$REPO/web" ci --silent
  else npm --prefix "$REPO/web" install --silent; fi
  PLAYWRIGHT=(npx --prefix "$REPO/web" playwright)
else
  PLAYWRIGHT=(npx --yes "playwright@$PLAYWRIGHT_VERSION")
fi

echo "setup: Playwright with Chromium"
if ! "${PLAYWRIGHT[@]}" install --with-deps chromium >/tmp/wedding-playwright-install.log 2>&1; then
  echo "setup: WARNING Playwright's Chromium could not be installed (see /tmp/wedding-playwright-install.log);" \
       "end-to-end tests and screenshots use an installed Chrome/Chromium (or PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH) instead, and fail if there is none." >&2
fi

echo "setup: done"
