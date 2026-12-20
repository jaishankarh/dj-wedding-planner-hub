#!/usr/bin/env bash
# Runs the API against the dev database on http://127.0.0.1:${API_PORT:-8000}
# (health: /api/health). Run the session-start hook first. No access log: the API writes
# its own scrubbed `request` line per call (ADR-021).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
exec "$UV" run --frozen uvicorn wedding_api.app:app --host 127.0.0.1 --port "${API_PORT:-8000}" --no-access-log "$@"
