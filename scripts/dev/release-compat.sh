#!/usr/bin/env bash
# The release-compat check (#110): does a Release still work on this checkout's schema?
#
#   scripts/dev/release-compat.sh --release-dir DIR [--release SHA]
#
# DIR is a checkout of the Release (CI: production's, found by `wedding-release-compat find`;
# locally: `git worktree add /tmp/release <commit>`). On a fresh database: the Release's own
# code migrates and seeds it, this checkout's migrations run (the candidate schema), then the
# Release's own `wedding-release-compat smoke` runs its API against it. Exit 0 when it passes.
# The server comes from RELEASE_COMPAT_ADMIN_URL (CI), else the session's Postgres (pg.sh).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

RELEASE_DIR="" RELEASE_SHA=""
while [ $# -gt 0 ]; do
  case "$1" in
    --release-dir) RELEASE_DIR="$2"; shift 2 ;;
    --release) RELEASE_SHA="$2"; shift 2 ;;
    *) echo "usage: $0 --release-dir DIR [--release SHA]" >&2; exit 2 ;;
  esac
done
[ -n "$RELEASE_DIR" ] || { echo "usage: $0 --release-dir DIR [--release SHA]" >&2; exit 2; }
RELEASE_DIR="$(cd "$RELEASE_DIR" && pwd)"
RELEASE_SHA="${RELEASE_SHA:-$(git -C "$RELEASE_DIR" rev-parse HEAD)}"

# A Release from before #110 has no smoke of its own: the check passes with a note.
DECISION="$("$UV" run --frozen --project "$REPO/api" wedding-release-compat inspect \
  --release-dir "$RELEASE_DIR" --release "$RELEASE_SHA" --summary "${GITHUB_STEP_SUMMARY:-}")"
echo "$DECISION"
case "$DECISION" in *'"skip"'*) exit 0 ;; esac

if [ -z "${RELEASE_COMPAT_ADMIN_URL:-}" ]; then
  "$REPO/scripts/dev/pg.sh" start >/dev/null
  RELEASE_COMPAT_ADMIN_URL="$("$REPO/scripts/dev/pg.sh" url)"
fi
DB="release_compat_$$"
FAKES="$(mktemp -d)"
psql -q "$RELEASE_COMPAT_ADMIN_URL" -c "CREATE DATABASE $DB"
trap 'psql -q "$RELEASE_COMPAT_ADMIN_URL" -c "DROP DATABASE IF EXISTS $DB WITH (FORCE)" >/dev/null; rm -rf "$FAKES"' EXIT

# Seed data only (dev marker, fake providers): never a real database.
export APP_ENV=dev RELEASE="$RELEASE_SHA" FAKE_PROVIDER_DIR="$FAKES"
export DATABASE_URL="${RELEASE_COMPAT_ADMIN_URL%/*}/$DB"
export MIGRATOR_DATABASE_URL="$DATABASE_URL"

echo "== the Release ($RELEASE_SHA) migrates and seeds its own schema"
"$UV" run --frozen --project "$RELEASE_DIR/api" wedding-ops migrate
"$UV" run --frozen --project "$RELEASE_DIR/api" wedding-ops seed
echo "== this checkout's migrations (the candidate schema)"
"$UV" run --frozen --project "$REPO/api" wedding-release-compat migrate
echo "== the Release's own smoke against the candidate schema"
"$UV" run --frozen --project "$RELEASE_DIR/api" wedding-release-compat smoke
