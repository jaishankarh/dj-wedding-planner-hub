#!/usr/bin/env bash
# Where the build stands, read live from GitHub: progress per epic and spec, what is
# being built, ready or blocked, human work, open PRs and the next steps.
#   scripts/dev/status.sh          open work only
#   scripts/dev/status.sh --all    also finished epics and done tickets
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/status.py" "$@"
