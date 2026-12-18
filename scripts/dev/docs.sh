#!/usr/bin/env bash
# The docs site (ADR-026): two strict MkDocs Material builds of the Markdown in docs/.
#   scripts/dev/docs.sh build     both builds into site/ (gitignored; DOCS_OUT to change): site/staff =
#                                 manuals/ alone, site/full = everything else. Fails on any warning.
#                                 DOCS_TEST_BANNER=1 adds staging's TEST banner.
#   scripts/dev/docs.sh assemble <dir>   build, then lay the site out as it is hosted in <dir>
#                                 (full build at the root, staff build under manuals/): what the deploy publishes.
#   scripts/dev/docs.sh preview   build, then serve the site as it is hosted (full at /, manuals
#                                 at /manuals/) on http://127.0.0.1:8002 (DOCS_PORT to change).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

cmd="${1:-preview}"
OUT="${DOCS_OUT:-$REPO/site}"
run_mkdocs() { "$UV" run --frozen --project "$REPO/docs-site" mkdocs "$@"; }

build() {
  echo "== docs: staff build (manuals/)"
  run_mkdocs build --strict -q -f "$REPO/docs-site/mkdocs-staff.yml" -d "$OUT/staff"
  echo "== docs: full build (everything else)"
  run_mkdocs build --strict -q -f "$REPO/docs-site/mkdocs-full.yml" -d "$OUT/full"
}

# The hosted layout (the edge function relies on it): full build at the root, manuals under /manuals/.
assemble_into() {
  local root="$1"
  rm -rf "$root"; mkdir -p "$root"
  cp -r "$OUT/full/." "$root/"
  cp -r "$OUT/staff" "$root/manuals"
}

case "$cmd" in
  build) build ;;
  preview)
    build
    root="$OUT/preview"
    assemble_into "$root"
    echo "docs preview: http://127.0.0.1:${DOCS_PORT:-8002}/ (manuals at /manuals/)"
    exec python3 -m http.server "${DOCS_PORT:-8002}" --bind 127.0.0.1 --directory "$root"
    ;;
  assemble)
    [ -n "${2:-}" ] || { echo "usage: scripts/dev/docs.sh assemble <dir>" >&2; exit 2; }
    build
    assemble_into "$2"
    ;;
  *) echo "usage: scripts/dev/docs.sh build|preview|assemble <dir>" >&2; exit 2 ;;
esac
