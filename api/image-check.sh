#!/usr/bin/env bash
# Builds the API image and proves it works (Spec 0.1, #100); the `api-image` CI job runs it.
#
#   IMAGE_CHECK_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/image_check api/image-check.sh
#
# IMAGE_CHECK_DATABASE_URL: a throwaway database. It is reset and seeded (dev seed data).
# The containers use the host's network, so 127.0.0.1 in the URL is the host's Postgres.
# Optional: IMAGE_CHECK_PORT (default 18080), IMAGE_TAG (default wedding-api:check),
# PYTHON_IMAGE and ADAPTER_IMAGE (build args; see api/Dockerfile).
#
# It checks: the image builds; it carries the adapter, no pip, no test or docs file and no
# AWS credential; the ops command (wedding_api.ops_lambda.handler) answers `migrate`
# and `reset-and-seed` with the same reports as the `wedding-ops` CLI and fails an
# unknown command with 500; and the default command serves /api/health from the
# seeded database.
set -euo pipefail

api_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
url="${IMAGE_CHECK_DATABASE_URL:?set IMAGE_CHECK_DATABASE_URL to a throwaway database (it is reset)}"
port="${IMAGE_CHECK_PORT:-18080}"
tag="${IMAGE_TAG:-wedding-api:check}"
base="http://127.0.0.1:$port"
container=""

fail() { echo "FAIL $*" >&2; [ -n "$container" ] && docker logs "$container" >&2 || true; exit 1; }
ok() { echo "ok   $*"; }
stop() { [ -n "$container" ] && docker rm -f "$container" > /dev/null 2>&1 || true; container=""; }
trap stop EXIT

build_args=()
[ -n "${PYTHON_IMAGE:-}" ] && build_args+=(--build-arg "PYTHON_IMAGE=$PYTHON_IMAGE")
[ -n "${ADAPTER_IMAGE:-}" ] && build_args+=(--build-arg "ADAPTER_IMAGE=$ADAPTER_IMAGE")
docker build "${build_args[@]}" -t "$tag" "$api_dir"
ok "image builds"

# What the image carries.
docker run --rm --entrypoint sh "$tag" -c 'test -x /opt/extensions/lambda-adapter' || fail "no executable /opt/extensions/lambda-adapter"
found="$(docker run --rm --entrypoint sh "$tag" -c \
  "find / -xdev \( -name 'test_ops*.py' -o -name 'conftest.py' -o -name 'GLOSSARY.md' -o -name '.env' -o -name '.git' -o -name image-check.sh \) -not -path '/proc/*' 2>/dev/null" \
  | grep -v '/usr/local/lib/python' || true)"
[ -z "$found" ] || fail "the image carries files it must not: $found"
# GPG_KEY is the python base image's release-signing key fingerprint, public by design.
env_names="$(docker image inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$tag" | grep -v '^GPG_KEY=' || true)"
if grep -Eiq '^(AWS_(ACCESS|SECRET|SESSION)|[A-Z_]*(KEY|SECRET|PASSWORD|TOKEN|DATABASE_URL))=' <<< "$env_names"; then
  fail "the image's environment holds a credential"
fi
docker run --rm --entrypoint sh "$tag" -c '! python -m pip --version > /dev/null 2>&1 && ! command -v pip > /dev/null' \
  || fail "the image still has pip (the final stage uninstalls it, #154)"
ok "image carries the adapter, no pip, no tests, docs, .git or credential"

run() {  # run <command...>: start the image on the host network, wait for its port
  stop
  container="$(docker run -d --network host -e APP_ENV=dev -e RELEASE=image-check -e DATABASE_URL="$url" \
    -e AWS_LWA_PORT="$port" "$tag" "$@")"
  for _ in $(seq 1 60); do
    curl -s -o /dev/null "$base/" && return 0
    sleep 0.5
  done
  fail "the container did not listen on $port"
}

event() {  # event <json> <expected status>: POST an event as the adapter does; prints the body
  local body status
  body="$(curl -s -o - -w '\n%{http_code}' -X POST -H 'Content-Type: application/json' --data "$1" "$base/events")"
  status="${body##*$'\n'}"
  body="${body%$'\n'*}"
  [ "$status" = "$2" ] || fail "event $1 answered $status, expected $2: $body"
  printf '%s' "$body"
}

field() { python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get(sys.argv[2]))' "$1" "$2"; }

cli() {  # cli <args...>: the wedding-ops CLI in the same image, against the same database
  docker run --rm --network host -e APP_ENV=dev -e DATABASE_URL="$url" "$tag" wedding-ops "$@" | tail -n 1
}

# The ops function: the handler behind the adapter's pass-through path.
run wedding_api.ops_lambda.handler
report="$(event '{"command": "migrate"}' 200)"
case "$(field "$report" result)" in upgraded|up-to-date|skipped-unknown-revision) ;; *) fail "migrate reported $report" ;; esac
ok "ops: migrate -> $report"
report="$(event '{"command": "reset-and-seed"}' 200)"
[ "$(field "$report" result)" = seeded ] || fail "reset-and-seed reported $report"
ok "ops: reset-and-seed -> $report"
cli_report="$(cli reset-and-seed)"
[ "$report" = "$cli_report" ] || fail "ops reset-and-seed reported $report, the CLI $cli_report"
ok "ops: reset-and-seed reports what the CLI reports"
report="$(event '{"command": "migrate"}' 200)"
cli_report="$(cli migrate)"
[ "$report" = "$cli_report" ] || fail "ops migrate reported $report, the CLI $cli_report"
ok "ops: migrate reports what the CLI reports ($cli_report)"
report="$(event '{"command": "drop-everything"}' 500)"
[ "$(field "$report" result)" = unknown-command ] || fail "an unknown command reported $report"
ok "ops: an unknown command fails with 500 (FunctionError behind the adapter)"

# The API function: the default command against the seeded database.
run
health="$(curl -s -w '\n%{http_code}' "$base/api/health")"
[ "${health##*$'\n'}" = 200 ] || fail "/api/health answered ${health##*$'\n'}: ${health%$'\n'*}"
health="${health%$'\n'*}"
[ "$(field "$health" database)" = ok ] || fail "/api/health: $health"
[ "$(field "$health" release)" = image-check ] || fail "/api/health: $health"
[ "$(field "$health" schema_revision)" != None ] || fail "/api/health: $health"
ok "api: /api/health -> $health"

echo "API image check passed: $tag"
