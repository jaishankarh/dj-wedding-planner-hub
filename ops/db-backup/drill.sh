#!/usr/bin/env bash
# The Restore Drill (Spec 0.3, #123; ADR-013, ADR-017): restore a backup into a throw-away
# PostgreSQL inside AWS CloudShell in Mumbai, print the counts-only report, then delete the
# database and the downloaded backup, whether it worked, failed or was interrupted.
#
#   bash drill.sh staging              # first rehearsal: seed data only
#   bash drill.sh production           # the drill itself: the latest production backup
#   bash drill.sh production <key>     # a named backup (python3 restore.py list ...)
#
# Needs only a phone browser, CloudShell in ap-south-1 and your own AWS login. Never run it
# anywhere else: not on a laptop, not on a GitHub runner, never into staging (ADR-020).
# It refuses any region but ap-south-1. Exit codes are the restore tool's (0 done, 2 usage,
# 3 refused before restoring, 4 restore failed); an interrupt exits 130.
#
# Settings (env), for tests and unusual shells: PG_BIN (PostgreSQL server binaries; found or
# installed with dnf otherwise), RESTORE_TOOL (default: python3 restore.py beside this file),
# TMPDIR (where the throw-away directory goes).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT=5499

usage() {
  echo "usage: bash drill.sh staging|production [backup key]" >&2
  exit 2
}

environment="${1:-}"
key="${2:-}"
case "$environment" in staging | production) ;; *) usage ;; esac

region="${AWS_REGION:-$(aws configure get region 2>/dev/null || true)}"
if [ "$region" != "ap-south-1" ]; then
  echo "drill: refusing: the drill runs only in CloudShell in Mumbai (ap-south-1), not '${region:-unknown}'." >&2
  echo "drill: switch CloudShell's region to Asia Pacific (Mumbai) and run it again." >&2
  exit 2
fi
export AWS_REGION=ap-south-1 AWS_DEFAULT_REGION=ap-south-1

read -r -a tool <<<"${RESTORE_TOOL:-python3 $here/restore.py}"
key_args=()
[ -n "$key" ] && key_args=(--key "$key")

as_pg() {
  # PostgreSQL refuses to run as root (only in test containers; CloudShell's user isn't root).
  if [ "$(id -u)" = "0" ]; then runuser -u postgres -- "$@"; else "$@"; fi
}

work="$(mktemp -d "${TMPDIR:-/tmp}/restore-drill.XXXXXX")"
pg_bin=""

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  if [ -n "$pg_bin" ] && [ -s "$work/data/PG_VERSION" ]; then
    as_pg "$pg_bin/pg_ctl" -D "$work/data" -m immediate -w stop >/dev/null 2>&1 || true
    for _ in $(seq 1 50); do
      [ -e "$work/data/postmaster.pid" ] || break
      sleep 0.2
    done
  fi
  rm -rf "$work"
  if [ -e "$work" ]; then
    echo "drill: WARNING: could not remove $work: delete it by hand (rm -rf $work)" >&2
  else
    echo "drill: removed the throw-away database and the downloaded backup"
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [ -z "${RESTORE_TOOL:-}" ] && ! python3 -c 'import boto3' 2>/dev/null; then
  echo "drill: installing boto3 for the restore tool"
  pip3 install --user --quiet boto3
fi

# The PostgreSQL major the backup needs (the newer of its server's and its pg_dump's).
needed="$("${tool[@]}" needs --environment "$environment" ${key_args[@]+"${key_args[@]}"})"
echo "drill: this backup needs PostgreSQL $needed or newer"

major_of() { "$1/initdb" --version | grep -oE '[0-9]+' | head -1; }

find_bin() {
  local dir found
  found="$(command -v initdb 2>/dev/null || true)"
  for dir in "${PG_BIN:-}" "/usr/lib/postgresql/$needed/bin" "/usr/pgsql-$needed/bin" "${found%/initdb}"; do
    [ -n "$dir" ] && [ -x "$dir/initdb" ] || continue
    if [ "$(major_of "$dir")" -ge "$needed" ]; then
      echo "$dir"
      return 0
    fi
  done
  return 1
}

if ! pg_bin="$(find_bin)"; then
  echo "drill: installing the PostgreSQL $needed server (CloudShell: Amazon Linux, dnf)"
  sudo dnf install -y --quiet "postgresql${needed}-server" >/dev/null
  pg_bin="$(find_bin)" || {
    echo "drill: no PostgreSQL $needed server found or installable: ask the builder" >&2
    exit 2
  }
fi
export PATH="$pg_bin:$PATH"

# A throw-away cluster: its own directory, Unix socket only (no TCP), trust auth.
[ "$(id -u)" = "0" ] && chown postgres: "$work"
as_pg "$pg_bin/initdb" -D "$work/data" -U postgres --auth=trust -E UTF8 --no-locale >/dev/null
as_pg "$pg_bin/pg_ctl" -D "$work/data" -l "$work/postgres.log" -w \
  -o "-c listen_addresses='' -k $work -p $PORT" start >/dev/null
echo "drill: throw-away PostgreSQL $(major_of "$pg_bin") started in $work"

set +e
TARGET_DATABASE_URL="postgresql://postgres@/postgres?host=$work&port=$PORT" \
  "${tool[@]}" drill --environment "$environment" --download-dir "$work/download" ${key_args[@]+"${key_args[@]}"}
status=$?
set -e
exit "$status"
