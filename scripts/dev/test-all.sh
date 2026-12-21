#!/usr/bin/env bash
# Runs every test CI runs. Starts the local PostgreSQL 16 if it isn't running.
# Extra arguments go to the API's pytest run (e.g. -k health).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

"$REPO/scripts/dev/pg.sh" start
export TEST_DATABASE_URL="$("$REPO/scripts/dev/pg.sh" url)"

echo "== API (api/tests)"
"$UV" run --frozen pytest -n auto "$REPO/api/tests" "$@"

echo "== Backup job (ops/db-backup)"
(cd "$REPO/ops/db-backup" && TEST_PG_URL="$TEST_DATABASE_URL" "$UV" run --frozen pytest -q -p no:cacheprovider .)

echo "== Infrastructure (infra/check.sh: tofu fmt/validate if installed, IAM and module tests, app edge function)"
"$UV" run --no-project --with-requirements "$REPO/infra/bootstrap/tests/requirements.txt" \
  bash "$REPO/infra/check.sh"

echo "== Docs site (docs-site/: tests, then both strict builds)"
"$UV" run --frozen --project "$REPO/docs-site" pytest -q -p no:cacheprovider "$REPO/docs-site/tests"
"$REPO/scripts/dev/docs.sh" build

echo "== Docs edge function (docs-site/edge: Node tests against vectors from the Python signer)"
node --test "$REPO/docs-site/edge/edge.test.mjs"

if [ -f "$REPO/web/package.json" ]; then
  echo "== Web (web/: npm run test:all)"
  npm --prefix "$REPO/web" run test:all
fi

echo "== all tests passed"
