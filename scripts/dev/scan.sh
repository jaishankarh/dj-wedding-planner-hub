#!/usr/bin/env bash
# The vulnerability and secret scans (Spec 0.2, #154): the dependency-scan, image-scan and
# secret-scan CI checks run this, and so can you.
#
#   scripts/dev/scan.sh install      build the pinned scanners into $SCANNERS_DIR/bin
#   scripts/dev/scan.sh dependency   Python lock files and Node lock files (Trivy)
#   scripts/dev/scan.sh image        every image CI builds: today the API image (Docker, Trivy)
#   scripts/dev/scan.sh secret       the full git history (gitleaks)
#
# Each scan first proves the pinned scanner still catches the planted fixtures in
# security/fixtures/ (a canary), then scans the repository with those fixtures left out,
# then asks `wedding-scan-gate` for pass or fail: any high or critical finding fails unless
# security/accepted-findings.yaml accepts it; an expired or malformed entry fails; any
# secret fails and can never be accepted. Reports go to $SCAN_OUT (default .dev/scans);
# the result is added to $GITHUB_STEP_SUMMARY when set.
#
# The scanners are built from source with `go install` at pinned versions, so the Go
# checksum database verifies them (Go 1.21 or later on PATH; a newer toolchain is fetched
# when a scanner needs one). image: PYTHON_IMAGE and ADAPTER_IMAGE pass through as build
# args (see api/Dockerfile) for sessions that can't reach public.ecr.aws.
set -euo pipefail

TRIVY_VERSION=v0.76.2
GITLEAKS_VERSION=v8.30.1

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SCANNERS_DIR="${SCANNERS_DIR:-$REPO/.dev/scanners}"
BIN="$SCANNERS_DIR/bin"
OUT="${SCAN_OUT:-$REPO/.dev/scans}"
FIXTURES="security/fixtures"
SUMMARY="${GITHUB_STEP_SUMMARY:-}"
export TRIVY_CACHE_DIR="${TRIVY_CACHE_DIR:-$SCANNERS_DIR/trivy-cache}"
# Every image CI builds, as name=build context. Add an image here when CI starts building it.
IMAGES=(api=api)

gate() { uv run --quiet --frozen --project "$REPO/api" wedding-scan-gate "$@"; }
SUMMARY_ARGS=()
[ -n "$SUMMARY" ] && SUMMARY_ARGS=(--summary "$SUMMARY")
trivy() { "$BIN/trivy" --quiet "$@"; }
gitleaks() { "$BIN/gitleaks" --no-banner --log-level warn "$@"; }

install() {
  local stamp="$BIN/versions" want="trivy $TRIVY_VERSION gitleaks $GITLEAKS_VERSION"
  if [ -x "$BIN/trivy" ] && [ -x "$BIN/gitleaks" ] && [ "$(cat "$stamp" 2>/dev/null)" = "$want" ]; then
    echo "scanners: $want (already built)"
    return
  fi
  command -v go > /dev/null || { echo "scan: Go is needed to build the pinned scanners" >&2; exit 1; }
  mkdir -p "$BIN"
  echo "scanners: building $want"
  (
    export GOBIN="$BIN" GOPATH="$SCANNERS_DIR/go" GOFLAGS=-modcacherw GOTOOLCHAIN=auto CGO_ENABLED=0
    go install -ldflags "-s -w -X github.com/aquasecurity/trivy/pkg/version/app.ver=${TRIVY_VERSION#v}" \
      "github.com/aquasecurity/trivy/cmd/trivy@$TRIVY_VERSION"
    go install -ldflags "-s -w -X github.com/zricethezav/gitleaks/v8/version.Version=$GITLEAKS_VERSION" \
      "github.com/zricethezav/gitleaks/v8@$GITLEAKS_VERSION"
  )
  echo "$want" > "$stamp"
}

need_scanners() {
  [ -x "$BIN/trivy" ] && [ -x "$BIN/gitleaks" ] || install
}

# A fixture becomes a real file name only in a temporary copy, so the repository's own
# Dependabot and scans never see it as a lock file.
copy_fixtures() {  # copy_fixtures <dir> <into>
  local file
  for file in "$REPO/$FIXTURES/$1"/*.fixture; do
    cp "$file" "$2/$(basename "${file%.fixture}")"
  done
}

dependency() {
  need_scanners
  mkdir -p "$OUT"
  local canary
  canary="$(mktemp -d)"
  copy_fixtures vulnerable "$canary"
  trivy fs --scanners vuln --severity HIGH,CRITICAL --include-dev-deps --format json -o "$OUT/canary-dependency.json" "$canary"
  rm -rf "$canary"
  gate canary-vulns "$OUT/canary-dependency.json" --package lodash --package pyyaml

  # Every lock file in the repository: api/uv.lock, docs-site/uv.lock, web/package-lock.json, …
  (cd "$REPO" && trivy fs --scanners vuln --severity HIGH,CRITICAL --include-dev-deps \
    --skip-dirs "$FIXTURES" --skip-dirs .dev --skip-dirs '**/node_modules' --skip-dirs '**/.venv' \
    --format json -o "$OUT/dependency.json" .)
  gate vulns "$OUT/dependency.json" --scan dependency-scan "${SUMMARY_ARGS[@]}"
}

image() {
  need_scanners
  mkdir -p "$OUT"
  local build_args=() entry name context reports=()
  [ -n "${PYTHON_IMAGE:-}" ] && build_args+=(--build-arg "PYTHON_IMAGE=$PYTHON_IMAGE")
  [ -n "${ADAPTER_IMAGE:-}" ] && build_args+=(--build-arg "ADAPTER_IMAGE=$ADAPTER_IMAGE")
  for entry in "${IMAGES[@]}"; do
    name="${entry%%=*}" context="${entry#*=}"
    docker build "${build_args[@]}" -t "wedding-$name:scan" "$REPO/$context"
    trivy image --scanners vuln --severity HIGH,CRITICAL --format json -o "$OUT/image-$name.json" "wedding-$name:scan"
    reports+=("$OUT/image-$name.json")
  done
  gate vulns "${reports[@]}" --scan image-scan "${SUMMARY_ARGS[@]}"
}

secret() {
  need_scanners
  mkdir -p "$OUT"
  # No way to accept a secret: no ignore file, no inline allow comments (see .gitleaks.toml).
  [ ! -e "$REPO/.gitleaksignore" ] || { echo "scan: .gitleaksignore is not allowed: rotate the secret instead" >&2; exit 1; }
  if [ "$(git -C "$REPO" rev-parse --is-shallow-repository)" = true ]; then
    echo "scan: the clone is shallow; the secret scan needs the full history (fetch-depth: 0)" >&2
    exit 1
  fi

  # Canary: the planted secret, committed and then deleted in a scratch repository, is
  # still found in its history with the repository's own config.
  local canary
  canary="$(mktemp -d)"
  (
    cd "$canary"
    git init -q
    mkdir config
    cp "$REPO/$FIXTURES/secret/planted.env.fixture" config/app.env
    git add config/app.env
    git -c user.name=canary -c user.email=canary@example.invalid commit -q -m "plant"
    git rm -q config/app.env
    git -c user.name=canary -c user.email=canary@example.invalid commit -q -m "remove"
  )
  gitleaks git --config "$REPO/.gitleaks.toml" --ignore-gitleaks-allow --redact --exit-code 0 \
    --report-format json --report-path "$OUT/canary-secret.json" "$canary"
  rm -rf "$canary"
  gate canary-secrets "$OUT/canary-secret.json"

  # The history of the commit being checked (HEAD), not every branch the clone has: gitleaks'
  # default is `--all`, which would fail this commit for another branch's secret.
  gitleaks git --config "$REPO/.gitleaks.toml" --ignore-gitleaks-allow --redact --exit-code 0 \
    --log-opts="--full-history HEAD" --report-format json --report-path "$OUT/secret.json" "$REPO"
  gate secrets "$OUT/secret.json" "${SUMMARY_ARGS[@]}"
}

case "${1:-}" in
  install) install ;;
  dependency) dependency ;;
  image) image ;;
  secret) secret ;;
  *) echo "usage: scripts/dev/scan.sh install|dependency|image|secret" >&2; exit 2 ;;
esac
