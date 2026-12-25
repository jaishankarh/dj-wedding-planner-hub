"""The ops function's Lambda handler (Spec 0.1, #70).

A deploy workflow invokes the ops function with {"command": "migrate" | "seed" |
"reset-and-seed" | "ensure-super-admin" | "translate-catalogue" | "sign-out-person" (with "email") | "send-queue"}, so migrations and the staging reset run inside AWS with the
migrator credential and no database owner credential reaches a GitHub runner
(ADR-020). The function's image is the API's; its image command is
`wedding_api.ops_lambda.handler` (infra/modules/app, `ops_image_command`).

The payload may carry "request_id" (the deploy runner passes its run's): every log
line of the invocation carries it, or a fresh one when it is missing or not a UUID.

An SES event from EventBridge (`"source": "aws.ses"`, the Wedding domain's delivery status, Spec 4.5,
#192) runs `email-event` (`email_events.py`) with the event itself. SES's receipt rule (mail received on
the Wedding domain, Spec 5.3, #289) sends `Records` with `eventSource: aws:ses`: `triage-inbound`
(`triage_inbound.py`).

A successful run returns the same report `wedding-ops` prints. A refusal or an
unknown command raises `OpsFailed`: Lambda then sets FunctionError, so the workflow
step fails without parsing the payload. The message is the JSON report (no
connection URLs, no personal data).
"""

from __future__ import annotations

import json

from . import logs, ops


class OpsFailed(Exception):
    """The command was refused or not understood; the message is its JSON report."""


def handler(event, context=None) -> dict:
    given = event.get("request_id") if isinstance(event, dict) else None
    with logs.request_context(given):
        return _handle(event)


def _handle(event) -> dict:
    if isinstance(event, dict) and event.get("source") == "aws.ses":  # EventBridge (infra/modules/email_events)
        return _run("email-event", event=event)
    if isinstance(event, dict) and _is_receipt(event):  # the SES receipt rule (infra/bootstrap/inbound.tf)
        return _run("triage-inbound", event=event)
    command = event.get("command") if isinstance(event, dict) else None
    allowed = sorted(set(ops.COMMANDS) - ops.CLI_ONLY - ops.EVENT_ONLY)
    if not isinstance(command, str) or command not in allowed:
        raise OpsFailed(json.dumps({"command": str(command), "result": "unknown-command", "allowed": allowed}))
    params: dict[str, str] = {}
    if command == "sign-out-person":
        email = event.get("email")
        if not isinstance(email, str) or not email.strip():
            raise OpsFailed(json.dumps({"command": command, "result": "missing-email"}))
        params["email"] = email
    return _run(command, **params)


def _is_receipt(event: dict) -> bool:
    records = event.get("Records")
    return isinstance(records, list) and bool(records) and all(
        isinstance(r, dict) and r.get("eventSource") == "aws:ses" for r in records
    )


def _run(command: str, **params) -> dict:
    try:
        code, report = ops.run(command, **params)
    except SystemExit as missing:  # no migrator credential in SSM yet (#68)
        raise OpsFailed(json.dumps({"command": command, "result": "not-configured", "reason": str(missing)})) from None
    if code != 0:
        raise OpsFailed(json.dumps(report))
    return report
