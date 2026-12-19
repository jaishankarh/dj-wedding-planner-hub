#!/bin/sh
# The API image's entrypoint (Spec 0.1, #100). One image, two Lambda functions:
#   serve (the default command)       the API under /api, behind the Lambda Web Adapter
#   <module>.<handler>                a Lambda handler, served on the adapter's
#                                     pass-through path by wedding_api.lambda_events
#                                     (the ops function: wedding_api.ops_lambda.handler)
#   anything else                     run as given, e.g. `wedding-ops migrate`
set -eu
port="${AWS_LWA_PORT:-8080}"

if [ "$#" -eq 0 ] || [ "$1" = serve ]; then
  # No access log: request paths can carry link tokens, and logs stay scrubbed (ADR-021).
  exec uvicorn wedding_api.app:app --host 0.0.0.0 --port "$port" --no-access-log
fi

if [ "$#" -eq 1 ] && printf '%s' "$1" | grep -Eq '^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$'; then
  exec python -m wedding_api.lambda_events "$1"
fi

exec "$@"
