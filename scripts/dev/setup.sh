#!/usr/bin/env bash
# Installs everything a cloud dev session needs (ADR-020). Safe to run again.
# The Claude Code cloud environment runs and caches this; .devcontainer uses it too.
#
#   PostgreSQL 16, uv, the API's Python dependencies, the web app's Node
#   dependencies (web/), the docs site tooling (docs-site/), Playwright with Chromium and OpenTofu (for infra/check.sh).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

SUDO=""; [ "$(id -u)" = "0" ] || SUDO="sudo"
TOFU_VERSION="${TOFU_VERSION:-1.10.6}"  # infra/*/ requires >= 1.10.0
PLAYWRIGHT_VERSION="${PLAYWRIGHT_VERSION:-1.66.0}"  # only before web/ exists; web/package.json pins it

if [ ! -x /usr/lib/postgresql/16/bin/pg_ctl ]; then
  echo "setup: installing PostgreSQL 16"
  $SUDO apt-get update -qq
  DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq postgresql-16 >/dev/null
fi

if [ -z "$UV" ]; then
  echo "setup: installing uv"
  python3 -m pip install --quiet --user uv 2>/dev/null \
    || python3 -m pip install --quiet --user --break-system-packages uv
  UV="$(command -v uv)"
fi

echo "setup: Python dependencies (api/)"
"$UV" sync --project "$REPO/api" --frozen --quiet

echo "setup: docs site tooling (docs-site/: pinned MkDocs Material, from PyPI via uv)"
"$UV" sync --project "$REPO/docs-site" --frozen --quiet

if [ -f "$REPO/web/package.json" ]; then
  echo "setup: Node dependencies (web/)"
  if [ -f "$REPO/web/package-lock.json" ]; then npm --prefix "$REPO/web" ci --silent
  else npm --prefix "$REPO/web" install --silent; fi
  PLAYWRIGHT=(npx --prefix "$REPO/web" playwright)
else
  PLAYWRIGHT=(npx --yes "playwright@$PLAYWRIGHT_VERSION")
fi

echo "setup: Playwright with Chromium"
if ! "${PLAYWRIGHT[@]}" install --with-deps chromium >/tmp/wedding-playwright-install.log 2>&1; then
  echo "setup: WARNING Playwright's Chromium could not be installed (see /tmp/wedding-playwright-install.log);" \
       "end-to-end tests and screenshots use an installed Chrome/Chromium (or PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH) instead, and fail if there is none." >&2
fi

# OpenTofu, so infra/check.sh runs fmt and validate here as CI does. No AWS
# credentials are needed or ever installed (ADR-020); plan and apply run in GitHub Actions.
# Capture the output first: piping `tofu version` into head/grep -q can SIGPIPE it (exit 141) under pipefail.
tofu_now="$(command -v tofu >/dev/null && tofu version 2>/dev/null || true)"
if [[ "$tofu_now" != "OpenTofu v${TOFU_VERSION}"* ]]; then
  echo "setup: installing OpenTofu ${TOFU_VERSION}"
  tmp="$(mktemp -d)"
  base="https://github.com/opentofu/opentofu/releases/download/v${TOFU_VERSION}"
  zip="tofu_${TOFU_VERSION}_linux_amd64.zip"
  if curl -fsSL -o "$tmp/$zip" "$base/$zip" \
     && curl -fsSL -o "$tmp/SHA256SUMS" "$base/tofu_${TOFU_VERSION}_SHA256SUMS" \
     && (cd "$tmp" && grep " $zip\$" SHA256SUMS | sha256sum -c --quiet -) \
     && (cd "$tmp" && python3 -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extract('tofu', '.')" "$zip") \
     && $SUDO install -m 0755 "$tmp/tofu" /usr/local/bin/tofu; then
    tofu_now="$(tofu version)"
    echo "${tofu_now%%$'\n'*}"
  else
    echo "setup: WARNING OpenTofu ${TOFU_VERSION} could not be installed; infra/check.sh will skip fmt and validate (CI runs them)." >&2
  fi
  rm -rf "$tmp"
fi

echo "setup: done"
