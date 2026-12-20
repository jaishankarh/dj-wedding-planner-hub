#!/usr/bin/env bash
# Runs the API and the web app together against the seed data (and, once they
# exist, the fake providers): the web app on http://127.0.0.1:${WEB_PORT:-5173},
# the API on ${API_PORT:-8000}, reached through the web app under /api (same
# origin, as CloudFront serves it). /config.json reports APP_ENV and RELEASE.
# WEB_MODE=preview builds the web app and serves the production build under the exact
# Content Security Policy CloudFront sends (security/headers.json); the end-to-end tests use it.
# The default, `vite` dev, adds only what hot reload needs to the policy.
# Ctrl-C stops both.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
export API_PORT="${API_PORT:-8000}" WEB_PORT="${WEB_PORT:-5173}"
export RELEASE="${RELEASE:-dev-$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo local)}"

# Dev sessions and Playwright sign in far more than 5 times an hour: raise the code
# request limits here (the app's defaults, 5 per address and 30 per client, stay in force elsewhere).
export CODE_REQUESTS_PER_ADDRESS="${CODE_REQUESTS_PER_ADDRESS:-1000}" CODE_REQUESTS_PER_CLIENT="${CODE_REQUESTS_PER_CLIENT:-1000}"

# Postgres up, dev database migrated and seeded (does nothing extra if already done).
"$REPO/scripts/dev/session-start.sh" >/dev/null
[ -d "$REPO/web/node_modules" ] || npm --prefix "$REPO/web" ci --silent

"$REPO/scripts/dev/api.sh" --log-level warning &
API_PID=$!
trap 'kill "$API_PID" 2>/dev/null || true' EXIT INT TERM

echo "dev stack: web http://127.0.0.1:$WEB_PORT (API under /api, port $API_PORT), APP_ENV=$APP_ENV RELEASE=$RELEASE"
cd "$REPO/web"
if [ "${WEB_MODE:-dev}" = "preview" ]; then
  npx vite build --logLevel warn
  npx vite preview --clearScreen false
else
  npx vite --clearScreen false
fi
