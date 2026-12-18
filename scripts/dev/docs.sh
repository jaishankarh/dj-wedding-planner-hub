#!/usr/bin/env bash
# The docs site (ADR-026): two strict MkDocs Material builds of the Markdown in docs/.
#   scripts/dev/docs.sh build     both builds into site/ (gitignored): site/staff = manuals/ alone,
#                                 site/full = everything else. Fails on any warning.
#   scripts/dev/docs.sh preview   build, then serve the site as it is hosted (full at /, manuals
#                                 at /manuals/) on http://127.0.0.1:8002 (DOCS_PORT to change).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

cmd="${1:-preview}"
run_mkdocs() { "$UV" run --frozen --project "$REPO/docs-site" mkdocs "$@"; }

build() {
  echo "== docs: staff build (manuals/)"
  run_mkdocs build --strict -q -f "$REPO/docs-site/mkdocs-staff.yml" -d "$REPO/site/staff"
  echo "== docs: full build (everything else)"
  run_mkdocs build --strict -q -f "$REPO/docs-site/mkdocs-full.yml" -d "$REPO/site/full"
}

case "$cmd" in
  build) build ;;
  preview)
    build
    root="$REPO/site/preview"
    rm -rf "$root"; mkdir -p "$root"
    cp -r "$REPO/site/full/." "$root/"
    cp -r "$REPO/site/staff" "$root/manuals"
    echo "docs preview: http://127.0.0.1:${DOCS_PORT:-8002}/ (manuals at /manuals/)"
    exec python3 -m http.server "${DOCS_PORT:-8002}" --bind 127.0.0.1 --directory "$root"
    ;;
  *) echo "usage: scripts/dev/docs.sh build|preview" >&2; exit 2 ;;
esac
