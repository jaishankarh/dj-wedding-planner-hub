#!/usr/bin/env bash
# Session-start hook (.claude/settings.json → SessionStart). Starts PostgreSQL 16,
# creates the dev database, migrates (which writes the environment marker `dev`),
# seeds and translates the Catalogue with the fake translator. Running it again does
# nothing extra.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

if [ -z "$UV" ] || [ ! -x /usr/lib/postgresql/16/bin/pg_ctl ]; then
  "$REPO/scripts/dev/setup.sh"
  source "$REPO/scripts/dev/common.sh"
fi
"$UV" sync --project "$REPO/api" --frozen --quiet

"$REPO/scripts/dev/pg.sh" start
DB="${DATABASE_URL##*/}"
if [ -z "$(psql "$("$REPO/scripts/dev/pg.sh" url)" -Atc "SELECT 1 FROM pg_database WHERE datname = '$DB'")" ]; then
  createdb -h 127.0.0.1 -p "$WEDDING_PG_PORT" -U postgres "$DB"
fi

"$UV" run --quiet wedding-ops migrate
"$UV" run --quiet wedding-ops seed
"$UV" run --quiet wedding-ops translate-catalogue

# Make the dev settings visible to the session's later commands.
if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  grep -qs '^export APP_ENV=' "$CLAUDE_ENV_FILE" || {
    echo "export APP_ENV=$APP_ENV"
    echo "export WEDDING_PG_PORT=$WEDDING_PG_PORT"
    echo "export DATABASE_URL=$DATABASE_URL"
  } >> "$CLAUDE_ENV_FILE"
fi
echo "dev database ready: APP_ENV=$APP_ENV on port $WEDDING_PG_PORT; API: scripts/dev/api.sh; tests: scripts/dev/test-all.sh"
