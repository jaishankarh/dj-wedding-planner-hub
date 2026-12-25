#!/usr/bin/env bash
# Offline checks for the OpenTofu code (ADR-027). No AWS credentials needed.
#   bash infra/check.sh
# Runs: tofu fmt -check, tofu init -backend=false + validate for each root, and
# the stack's domain test (tofu test, mock providers), the bootstrap's IAM tests and
# the modules' HCL tests (python-hcl2), and the app
# distribution's edge function against its table of paths (Node). CI runs the same script.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

if command -v tofu >/dev/null; then
  tofu fmt -check -recursive "${here}"
  for root in "${here}"/bootstrap "${here}"/staging "${here}"/production; do
    [ -d "${root}" ] || continue
    echo "validate ${root#"${here}"/}"
    tofu -chdir="${root}" init -backend=false -input=false >/dev/null
    tofu -chdir="${root}" validate
  done
  # The wedding domain through a stack, planned and applied against mock providers (#225).
  echo "test modules/stack (mock providers)"
  tofu -chdir="${here}/modules/stack" init -backend=false -input=false >/dev/null
  tofu -chdir="${here}/modules/stack" test
else
  echo "tofu not installed: skipping fmt and validate (CI runs them)" >&2
  [ -z "${CI:-}" ] || exit 1
fi

python3 -m unittest discover -s "${here}/bootstrap/tests" -t "${here}/bootstrap/tests"
python3 -m unittest discover -s "${here}/modules/docs/tests" -t "${here}/modules/docs/tests"
python3 -m unittest discover -s "${here}/modules/cdn/tests" -t "${here}/modules/cdn/tests"
python3 -m unittest discover -s "${here}/modules/app/tests" -t "${here}/modules/app/tests"
python3 -m unittest discover -s "${here}/modules/parameters/tests" -t "${here}/modules/parameters/tests"
python3 -m unittest discover -s "${here}/modules/keys/tests" -t "${here}/modules/keys/tests"
python3 -m unittest discover -s "${here}/modules/alarms/tests" -t "${here}/modules/alarms/tests"
python3 -m unittest discover -s "${here}/modules/backup/tests" -t "${here}/modules/backup/tests"
python3 -m unittest discover -s "${here}/modules/email_events/tests" -t "${here}/modules/email_events/tests"
python3 -m unittest discover -s "${here}/modules/email_queue/tests" -t "${here}/modules/email_queue/tests"
python3 -m unittest discover -s "${here}/modules/inbound_mail/tests" -t "${here}/modules/inbound_mail/tests"
python3 -m unittest discover -s "${here}/modules/stack/tests" -t "${here}/modules/stack/tests"
node --test "${here}/modules/cdn/edge/app-routes.test.mjs"
