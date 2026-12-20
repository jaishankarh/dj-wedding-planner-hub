# Sourced by the scripts in scripts/dev. Sets REPO, UV and the dev settings.
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PATH="/usr/lib/postgresql/16/bin:$HOME/.local/bin:$PATH"
UV="$(command -v uv || true)"
export UV_PROJECT="$REPO/api"
export APP_ENV="${APP_ENV:-dev}"
export WEDDING_PG_PORT="${WEDDING_PG_PORT:-54316}"
# The two database roles, as in staging and production (api/sql/database-roles.sql, #157):
# the API as wedding_app (rows only), migrations and seed as wedding_migrator (owns public).
export DATABASE_URL="${DATABASE_URL:-postgresql://wedding_app@127.0.0.1:$WEDDING_PG_PORT/wedding_dev}"
export MIGRATOR_DATABASE_URL="${MIGRATOR_DATABASE_URL:-postgresql://wedding_migrator@127.0.0.1:$WEDDING_PG_PORT/wedding_dev}"
