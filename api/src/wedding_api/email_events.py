"""Delivery, bounce and complaint status from SES (Spec 4.5, #192).

    record(engine, event, now) -> {"command": "email-event", "result": ...}

`event` is what EventBridge sends the ops function (`ops_lambda.handler`): SES's event record of the
Wedding domain's configuration set as `detail` (infra/modules/email_events). The email is found by
(provider, provider message id) and its status, and its Invitation Dispatch's, only ever moves
forward, in the order of `dispatch._RANK`.

    Delivery                   delivered
    Bounce, permanent          bounced; the address's Contact becomes `bouncing`
    Bounce, any other kind     recorded only
    Complaint                  complained; the Contact becomes `complained` (a `not-spam` report: recorded only)
    Reject                     failed, and the `email send failed` event the Error Alarm watches
    DeliveryDelay              recorded only

`result` is `recorded`, `duplicate` (this EventBridge event was recorded before), `unknown` (no such
email: counted and dropped) or `ignored` (another kind of event, or not one we understand). An event
can arrive twice (EventBridge and Lambda retry); the second is a no-op.

The Contact is marked by the address the email went to, so a shared address is marked for every
Household that has it, and correcting the address (which links another Contact) clears the mark.
A Gmail account reports nothing: its emails stay `handed_over`.

Logs carry ids, statuses, counts and codes only: never an address or SES's diagnostic text (ADR-021).
"""

from __future__ import annotations

import json
from datetime import datetime

import sqlalchemy as sa

from . import logs
from .contact_normalise import InvalidContact, normalise_email
from .dispatch import _RANK, Dispatches

# `fake` is the dev and test sender's name; nothing in staging or production is recorded under it.
PROVIDERS = ("ses", "fake")
# eventType -> the field of the record that carries its details
KINDS = {"Delivery": "delivery", "Bounce": "bounce", "Complaint": "complaint", "Reject": "reject", "DeliveryDelay": "deliveryDelay"}


def _read(event) -> tuple[str, str, str, str, dict] | None:
    """(kind, message id, event id, time, details) of an SES event, or None if it isn't one we take."""
    try:
        detail = event["detail"]
        kind = detail["eventType"]
        details = detail[KINDS[kind]]
        message_id, event_id = detail["mail"]["messageId"], event["id"]
        at = details.get("timestamp") or event["time"]
        datetime.fromisoformat(at)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return kind, str(message_id), str(event_id), at, details


def _outcome(kind: str, details: dict) -> tuple[str, str | None, bool, str | None]:
    """(status, detail code, whether it moves the status, the bounce state it puts on the Contact)."""
    if kind == "Delivery":
        return "delivered", None, True, None
    if kind == "Bounce":
        bounce = str(details.get("bounceType", "")).lower()
        if bounce == "permanent":
            return "bounced", "bounce_permanent", True, "bouncing"
        return "bounced", "bounce_transient" if bounce == "transient" else "bounce_undetermined", False, None
    if kind == "Complaint":
        if details.get("complaintFeedbackType") == "not-spam":
            return "complained", "not_spam", False, None
        return "complained", "complaint", True, "complained"
    if kind == "Reject":
        return "failed", "rejected", True, None
    return "handed_over", "delayed", False, None


def record(engine: sa.Engine, event, now: datetime) -> dict:
    report = {"command": "email-event"}
    found = _read(event)
    if found is None:
        logs.event("email event", result="ignored", count=1)
        return {**report, "result": "ignored"}
    kind, message_id, event_id, at_text, details = found
    at = datetime.fromisoformat(at_text)
    status, code, moves, bounce_state = _outcome(kind, details)
    with engine.begin() as conn:
        email = conn.execute(  # locked before the Dispatch, as Cancel and the queue worker do
            sa.text(
                "SELECT id, stream, recipient, sending_account, status, status_history FROM emails"
                " WHERE provider = ANY(:providers) AND provider_message_id = :mid FOR UPDATE"
            ),
            {"providers": list(PROVIDERS), "mid": message_id},
        ).one_or_none()
        if email is None:
            logs.event("email event", result="unknown", count=1)
            return {**report, "result": "unknown"}
        if any(entry.get("event") == event_id for entry in email.status_history):
            logs.event("email event", email=email.id, result="duplicate", count=1)
            return {**report, "result": "duplicate"}
        current = email.status
        if moves and _RANK[status] > _RANK[current]:
            current = status
        entry = {"status": status, "at": at.isoformat(), "event": event_id, **({"detail": code} if code else {})}
        conn.execute(
            sa.text("UPDATE emails SET status = :status, status_history = status_history || CAST(:entry AS jsonb) WHERE id = :id"),
            {"status": current, "entry": json.dumps([entry]), "id": email.id},
        )
        dispatch_id = conn.execute(sa.text("SELECT id FROM invitation_dispatches WHERE email_id = :id"), {"id": email.id}).scalar()
        if dispatch_id is not None:
            Dispatches(engine, lambda: now).record_status_on(
                conn, dispatch_id, status, at=at, provider_event_id=f"ses:{event_id}", detail_code=code, moves=moves
            )
        if bounce_state is not None:
            _mark_contact(conn, email.recipient, bounce_state, at)
    logs.event("email event", email=email.id, account=email.sending_account, email_status=current, result="recorded")
    if status == "failed":
        logs.event("email send failed", level="warning", stream=email.stream, error_code=code)
    return {**report, "result": "recorded", "status": current}


def _mark_contact(conn: sa.Connection, address: str, state: str, at: datetime) -> None:
    try:
        value = normalise_email(address)
    except InvalidContact:
        return
    conn.execute(  # a complaint is never downgraded to a bounce
        sa.text(
            "UPDATE contacts SET bounce_state = :state, bounce_state_at = :at"
            " WHERE kind = 'email' AND value = :value AND bounce_state NOT IN (:state, 'complained')"
        ),
        {"state": state, "at": at, "value": value},
    )
