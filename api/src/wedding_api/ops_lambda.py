"""The ops function's Lambda handler (Spec 0.1, #70).

A deploy workflow invokes the ops function with {"command": "migrate" | "seed" |
"reset-and-seed" | "ensure-super-admin" | "translate-catalogue" | "sign-out-person" (with "email")}, so migrations and the staging reset run inside AWS with the
migrator credential and no database owner credential reaches a GitHub runner
(ADR-020). The function's image is the API's; its image command is
`wedding_api.ops_lambda.handler` (infra/modules/app, `ops_image_command`).

A successful run returns the same report `wedding-ops` prints. A refusal or an
unknown command raises `OpsFailed`: Lambda then sets FunctionError, so the workflow
step fails without parsing the payload. The message is the JSON report (no
connection URLs, no personal data).
"""

from __future__ import annotations

import json

from . import ops


class OpsFailed(Exception):
    """The command was refused or not understood; the message is its JSON report."""


def handler(event, context=None) -> dict:
    command = event.get("command") if isinstance(event, dict) else None
    if not isinstance(command, str) or command not in ops.COMMANDS:
        raise OpsFailed(json.dumps({"command": str(command), "result": "unknown-command", "allowed": sorted(ops.COMMANDS)}))
    params: dict[str, str] = {}
    if command == "sign-out-person":
        email = event.get("email")
        if not isinstance(email, str) or not email.strip():
            raise OpsFailed(json.dumps({"command": command, "result": "missing-email"}))
        params["email"] = email
    try:
        code, report = ops.run(command, **params)
    except SystemExit as missing:  # no migrator credential in SSM yet (#68)
        raise OpsFailed(json.dumps({"command": command, "result": "not-configured", "reason": str(missing)})) from None
    if code != 0:
        raise OpsFailed(json.dumps(report))
    return report
