#!/usr/bin/env bash
# Session-start hook (.claude/settings.json → SessionStart). Starts PostgreSQL 16,
# creates the dev database and its two roles (api/sql/database-roles.sql), migrates as
# wedding_migrator (which writes the environment marker `dev`), seeds and translates the
# Catalogue with the fake translator. The API then runs as wedding_app. Running it again
# does nothing extra.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

if [ -z "$UV" ] || [ ! -x /usr/lib/postgresql/16/bin/pg_ctl ]; then
  "$REPO/scripts/dev/setup.sh"
  source "$REPO/scripts/dev/common.sh"
fi
"$UV" sync --project "$REPO/api" --frozen --quiet

"$REPO/scripts/dev/pg.sh" start
DB="${DATABASE_URL##*/}"
ADMIN_URL="$("$REPO/scripts/dev/pg.sh" url)"
DB_URL="$("$REPO/scripts/dev/pg.sh" url "$DB")"
if [ -z "$(psql "$ADMIN_URL" -Atc "SELECT 1 FROM pg_database WHERE datname = '$DB'")" ]; then
  createdb -h 127.0.0.1 -p "$WEDDING_PG_PORT" -U postgres "$DB"
fi
psql -q -v ON_ERROR_STOP=1 "$DB_URL" -f "$REPO/api/sql/database-roles.sql"
# A dev database made before the roles: hand its tables to the migrator (dev only).
psql -q -v ON_ERROR_STOP=1 "$DB_URL" -f "$REPO/scripts/dev/adopt-dev-database.sql"

"$UV" run --quiet wedding-ops migrate
"$UV" run --quiet wedding-ops seed
"$UV" run --quiet wedding-ops translate-catalogue

# Make the dev settings visible to the session's later commands.
if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  grep -qs '^export MIGRATOR_DATABASE_URL=' "$CLAUDE_ENV_FILE" || {
    echo "export APP_ENV=$APP_ENV"
    echo "export WEDDING_PG_PORT=$WEDDING_PG_PORT"
    echo "export DATABASE_URL=$DATABASE_URL"
    echo "export MIGRATOR_DATABASE_URL=$MIGRATOR_DATABASE_URL"
  } >> "$CLAUDE_ENV_FILE"
fi
echo "dev database ready: APP_ENV=$APP_ENV on port $WEDDING_PG_PORT (API as wedding_app, migrations as wedding_migrator); API: scripts/dev/api.sh; tests: scripts/dev/test-all.sh"
