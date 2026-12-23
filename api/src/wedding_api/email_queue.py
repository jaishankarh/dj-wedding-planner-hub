"""The Email Queue and the daily budget (Spec 4.5, #189, ADR-029).

Every email that isn't a One-Time Code is queued by `SendingAccount.submit` with a message reference
(kind and id). The worker hands waiting emails over, oldest first:

- on the Wedding domain at SES's per-second rate, with no budget;
- on a Gmail account while the rolling 24-hour count of handed-over recipients (codes included) is under
  the daily budget (Super Admin setting, 1 to 2000, default 400, in the settings history).

The worker is `run_once`: `wedding-ops send-queue`, run by the ops function from an EventBridge Scheduler
schedule every 5 minutes (infra/modules/email_queue), and nudged at once by `SendingAccount.nudge` and
`POST /api/email-queue/run`. One run at a time: an advisory lock makes an overlapping run answer `busy`
and do nothing, so an email is never handed over twice. A run that dies between the hand-over and the
write of its status could hand that one email over again on the next run; nothing is ever lost.

A grant refused on Gmail (the connection's state, or the sender reporting it) holds the queue: nothing is
handed over or failed until Gmail is reconnected. A switch of Sending Account applies to everything not
yet handed over: each email takes the account chosen when it goes.

    GET  /api/email-queue/summary       counts only (Bulk Send, Manage Settings or Manage Hot Periods)
    POST /api/email-queue/run           one pass now (the same callers)
    PUT  /api/settings/email-budget     {"daily_budget": 1..2000} (Manage Settings: the Super Admin only)

Logs carry counts, ids and statuses only (ADR-021).
"""

from __future__ import annotations

import heapq
import json
import time
from datetime import timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from . import logs, permissions
from .planning_settings import _record
from .providers import GrantRefused
from .route_policy import require, require_any
from .sending_account import OUTCOMES, RENDERERS, RenderNotReady, SendingAccount, Withdrawn, error_code_for

LOCK_KEY = 0x454D4C51  # "EMLQ": the one advisory lock of the worker
BUDGET_RANGE = (1, 2000)
SES_PER_SECOND = 10
RUN_LIMIT = 500  # emails per run: the next run (5 minutes later) carries on
RUN_SECONDS = 240  # the ops function's timeout is 300
COUNTED = ("handed_over", "delivered", "bounced", "complained")

logs.register_field("handed_over_count", "count")
logs.register_field("failed_count", "count")
logs.register_field("waiting_count", "count")


class BudgetError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


def _used(conn: sa.Connection, now) -> int:
    return conn.execute(
        sa.text(
            "SELECT count(*) FROM emails WHERE sending_account = 'gmail' AND handed_over_at > :since AND status = ANY(:counted)"
        ),
        {"since": now - timedelta(hours=24), "counted": list(COUNTED)},
    ).scalar_one()


def _waiting(conn: sa.Connection) -> int:
    return conn.execute(sa.text("SELECT count(*) FROM emails WHERE status = 'queued'")).scalar_one()


def _hold_reason(account: str, state: str, sender) -> str | None:
    if account != "gmail":
        return None
    if state == "grant_refused":
        return "grant_refused"
    return None if state == "connected" and sender is not None else "gmail_not_ready"


# ---- The worker -------------------------------------------------------------------------------


def run_once(sending: SendingAccount, *, limit: int = RUN_LIMIT, seconds: float = RUN_SECONDS, per_second: int = SES_PER_SECOND, pause=time.sleep) -> dict:
    from . import email_renderers  # noqa: F401  registers the kinds' renderers

    engine = sending.engine
    lock = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    try:
        if not lock.execute(sa.text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar():
            logs.event("email queue run", result="busy")
            return {"command": "send-queue", "result": "busy", "handed_over": 0}
        try:
            report = _pass(sending, limit, seconds, per_second, pause)
        finally:
            lock.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
    finally:
        lock.close()
    logs.event(
        "email queue run", level="warning" if report["result"] == "held" else "info", result=report["result"],
        count=report["handed_over"], failed_count=report["failed"], waiting_count=report["waiting"],
        **({"error_code": report["reason"]} if report.get("reason") else {}),
    )
    return report


def _pass(sending: SendingAccount, limit, seconds, per_second, pause) -> dict:
    engine, started = sending.engine, time.monotonic()
    with engine.connect() as conn:
        settings = conn.execute(sa.text("SELECT chosen_account, daily_budget, gmail_state FROM sending_account_settings WHERE id = 1")).one()
        account = settings.chosen_account
        sender = sending.sender_for(account)
        report = {"command": "send-queue", "result": "ran", "account": account, "handed_over": 0, "failed": 0, "cancelled": 0}
        held = _hold_reason(account, settings.gmail_state, sender)
        if held:
            return {**report, "result": "held", "reason": held, "waiting": _waiting(conn)}
        room = None if account == "wedding_domain" else max(0, settings.daily_budget - _used(conn, sending.now()))
        take = limit if room is None else min(limit, room)
        waiting = conn.execute(
            sa.text("SELECT id, stream, recipient, message_kind, message_id FROM emails WHERE status = 'queued' ORDER BY seq LIMIT :n"),
            {"n": take},
        ).all()
    context = sending.render_context()
    for row in waiting:
        if time.monotonic() - started > seconds:
            break
        outcome, detail = _hand_over(sending, sender, account, row, context)
        if outcome == "held":
            sending.mark_grant_refused()
            report["result"], report["reason"] = "held", "grant_refused"
            break
        if outcome in ("skipped", "waiting_on_setting"):  # taken by another writer, or can't be rendered here
            continue
        report[outcome] += 1
        if outcome == "handed_over" and account == "wedding_domain":
            pause(1 / per_second)
    with engine.connect() as conn:
        report["waiting"] = _waiting(conn)
    return report


def _hand_over(sending: SendingAccount, sender, account, row, context) -> tuple[str, str | None]:
    """Claim, render and hand over one queued email; write its outcome. Returns (outcome, error code).

    The row is locked from before the render until the outcome is written, so a Cancel either withdraws
    it first (then it is skipped here) or waits and finds it handed over. A run that dies in between
    leaves it queued, to be handed over again."""
    now = sending.now()
    sent = None
    error: str | None = None
    status = "handed_over"
    renderer = RENDERERS.get(row.message_kind)
    with sending.engine.begin() as claim:
        claimed = claim.execute(
            sa.text("SELECT 1 FROM emails WHERE id = :id AND status = 'queued' FOR UPDATE SKIP LOCKED"), {"id": row.id}
        ).first()
        if claimed is None:
            return "skipped", None
        if renderer is None:
            status, error = "failed", "no_renderer"
        else:
            try:
                with sending.engine.connect() as conn:
                    message = renderer(conn, row.message_id, context)
            except RenderNotReady:
                logs.event("email not handed over", level="warning", email=row.id, stream=row.stream, error_code="render_not_ready")
                return "waiting_on_setting", None
            except Withdrawn as withdrawn:
                message, status, error = None, "cancelled", withdrawn.code
            except Exception:  # noqa: BLE001 - never the exception's text: it could hold a name
                message, status, error = None, "failed", "render_failed"
            if status != "failed" and message is None:
                status = "cancelled"
            elif status == "handed_over":
                try:
                    sent = sender.send(
                        row.stream, row.recipient, message.subject, message.text, message.html, message.unsubscribe_line
                    )
                except GrantRefused:
                    return "held", None
                except Exception as failure:  # noqa: BLE001
                    status, error = "failed", error_code_for(failure)
        provider = sent.provider if sent else getattr(sender, "provider", None)
        message_id = sent.provider_message_id if sent else None
        claim.execute(
            sa.text(
                "UPDATE emails SET status = :status, sending_account = :account, provider = :provider,"
                " provider_message_id = :mid, error_code = :error, handed_over_at = :handed,"
                " status_history = status_history || CAST(:entry AS jsonb) WHERE id = :id"
            ),
            {
                "status": status, "account": account, "provider": provider, "mid": message_id, "error": error,
                "handed": now if sent else None, "entry": json.dumps([{"status": status, "at": now.isoformat()}]), "id": row.id,
            },
        )
        if row.message_kind in OUTCOMES:
            OUTCOMES[row.message_kind](
                claim, row.message_id, status, at=now, account=account, provider=provider,
                provider_message_id=message_id, error_code=error,
            )
    if error in ("no_renderer", "render_failed"):  # a failed send the sender never saw (the senders log their own)
        logs.event("email send failed", level="warning", stream=row.stream, account=account, error_code=error)
    fields = dict(email=row.id, stream=row.stream, account=account, email_status=status)
    if status == "handed_over":
        logs.event("email handed over", **fields)
    else:
        logs.event("email not handed over", level="warning" if status == "failed" else "info", **({"error_code": error} if error else {}), **fields)
    return status, error


# ---- The summary ------------------------------------------------------------------------------


def summary(conn: sa.Connection, now, extra: int = 0) -> dict:
    """Counts only: nothing about who is waiting or what they are waiting for. `extra` emails queued
    now are counted behind the waiting ones (a Bulk send preview); `waiting` doesn't include them."""
    s = conn.execute(sa.text("SELECT chosen_account, daily_budget, gmail_state FROM sending_account_settings WHERE id = 1")).one()
    queued = [r.queued_at for r in conn.execute(sa.text("SELECT queued_at FROM emails WHERE status = 'queued' ORDER BY seq"))]
    used = _used(conn, now)
    out = {
        "account": s.chosen_account, "grant_state": s.gmail_state, "daily_budget": s.daily_budget, "used_24h": used,
        "waiting": len(queued), "oldest_queued_at": min(queued).isoformat() if queued else None,
        "going_next_24h": 0, "expected_empty_at": None,
    }
    queued += [now] * extra
    if not queued:
        return out
    if s.chosen_account == "wedding_domain":
        out["going_next_24h"] = len(queued)
        out["expected_empty_at"] = (now + timedelta(seconds=len(queued) / SES_PER_SECOND)).isoformat()
        return out
    if s.gmail_state != "connected":
        return out  # held: nothing goes until Gmail is reconnected
    # Each handed-over email frees its place 24 hours after it went; a place is used again 24 hours after each use.
    freed = [r.handed_over_at + timedelta(hours=24) for r in conn.execute(
        sa.text("SELECT handed_over_at FROM emails WHERE sending_account = 'gmail' AND handed_over_at > :since AND status = ANY(:c)"),
        {"since": now - timedelta(hours=24), "c": list(COUNTED)},
    )]
    places = [now] * max(0, s.daily_budget - used) + freed
    heapq.heapify(places)
    last = None
    for _ in queued:
        at = max(heapq.heappop(places), now)
        heapq.heappush(places, at + timedelta(hours=24))
        last = at
        if at < now + timedelta(hours=24):  # a place freed exactly a day on is tomorrow's
            out["going_next_24h"] += 1
    out["expected_empty_at"] = last.isoformat()
    return out


# ---- The budget -------------------------------------------------------------------------------


def set_budget(conn: sa.Connection, value, by) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not BUDGET_RANGE[0] <= value <= BUDGET_RANGE[1]:
        raise BudgetError("invalid_daily_budget")
    old = conn.execute(sa.text("SELECT daily_budget FROM sending_account_settings WHERE id = 1 FOR UPDATE")).scalar_one()
    if old == value:
        return
    conn.execute(sa.text("UPDATE sending_account_settings SET daily_budget = :v, updated_at = now(), updated_by = :by WHERE id = 1"), {"v": value, "by": by.id})
    _record(conn, "daily_budget", old, value, by)


def email_queue_router(engine: sa.Engine, sending: SendingAccount) -> APIRouter:
    router = APIRouter()
    # Manage Hot Periods arrives with Hot Periods (#185); its holders read the summary for the Planning Digest.
    viewers = tuple(p for p in ("bulk_send", "manage_settings", "manage_hot_periods") if p in permissions.REGISTRY)

    @router.get("/api/email-queue/summary")
    def read(actor=require_any(*viewers)):
        with engine.connect() as conn:
            return summary(conn, sending.now())

    @router.post("/api/email-queue/run")
    def nudge(actor=require_any(*viewers)):
        report = sending.nudge(limit=100)
        return {k: v for k, v in report.items() if k != "command"}

    @router.put("/api/settings/email-budget")
    def budget(body: dict = Body(...), actor=require("manage_settings")):
        try:
            with engine.begin() as conn:
                set_budget(conn, body.get("daily_budget"), actor)
        except BudgetError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        logs.event("daily budget changed", by=actor.id)
        with engine.connect() as conn:
            return sending.overview(conn)

    return router
