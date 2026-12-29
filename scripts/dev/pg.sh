#!/usr/bin/env bash
# Local PostgreSQL 16 for cloud dev sessions and tests (ADR-020).
#
#   scripts/dev/pg.sh start    init the cluster if needed, start it (idempotent)
#   scripts/dev/pg.sh stop     stop it (idempotent)
#   scripts/dev/pg.sh status   exit 0 if it answers
#   scripts/dev/pg.sh url [db] print a connection URL (default db: postgres)
#
# Settings (env): WEDDING_PG_PORT (default 54316), WEDDING_PG_DIR (default
# /tmp/wedding-pg-$WEDDING_PG_PORT). Trust auth, listening on 127.0.0.1 only:
# this cluster only ever holds seed data. So it doesn't wait for the disk (fsync off), which
# makes the tests faster; if the VM crashes, delete the folder and start again.
set -euo pipefail

PG_BIN="${PG_BIN:-/usr/lib/postgresql/16/bin}"
PORT="${WEDDING_PG_PORT:-54316}"
DIR="${WEDDING_PG_DIR:-/tmp/wedding-pg-$PORT}"
DATA="$DIR/data"
LOG="$DIR/postgres.log"

as_pg() {
  if [ "$(id -u)" = "0" ]; then runuser -u postgres -- "$@"; else "$@"; fi
}

url() { echo "postgresql://postgres@127.0.0.1:$PORT/${1:-postgres}"; }

is_up() { "$PG_BIN/pg_isready" -q -h 127.0.0.1 -p "$PORT"; }

start() {
  if [ ! -s "$DATA/PG_VERSION" ]; then
    mkdir -p "$DIR"
    [ "$(id -u)" = "0" ] && chown postgres: "$DIR"
    as_pg "$PG_BIN/initdb" -D "$DATA" -U postgres --auth=trust -E UTF8 --locale=C.UTF-8 >/dev/null
  fi
  if is_up; then return 0; fi
  as_pg "$PG_BIN/pg_ctl" -D "$DATA" -l "$LOG" -w \
    -o "-p $PORT -c listen_addresses=127.0.0.1 -k $DIR -c fsync=off -c synchronous_commit=off -c full_page_writes=off" start >/dev/null
}

stop() {
  if [ -s "$DATA/PG_VERSION" ] && as_pg "$PG_BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1; then
    as_pg "$PG_BIN/pg_ctl" -D "$DATA" -m fast -w stop >/dev/null
  fi
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  status) is_up ;;
  url) url "${2:-}" ;;
  *) echo "usage: $0 start|stop|status|url [db]" >&2; exit 64 ;;
esac
