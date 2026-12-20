"""Ceremony days as Hot Periods by default (Spec 4.5, #193).

Every Ceremony with a date has one default Hot Period on its day, 06:00 to 23:59 India time (the
`hot_periods` row whose `ceremony_id` names it). It is on unless a Manage Hot Periods holder switches
it off or changes its hours; both survive a later move. The Ceremony's schedule decides the rest:

    sync(engine, scheduler, ceremony_id, by, now)   make the default match the Ceremony, then its schedule
    seed_defaults(conn, by)                         seed step: rows only, schedules come with Retry or the next move

- dated: the default exists on that date, keeping any changed hours and any switched-off state;
- *Date to be announced*, or removed: the default and its schedule are deleted.

A confirmed Schedule Change calls `sync` after it commits (a proposed one never does). The scheduler
call can't join the database transaction, so a refusal leaves the row saved as `not_in_place` and
Retry (Hot Periods screen) reconciles it again. Logs carry ids only: never Ceremony names (ADR-021).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time

import sqlalchemy as sa

from . import logs
from .hot_periods import IST, _reconcile
from .providers import ProviderError, Scheduler

DEFAULT_START = time(6, 0)
DEFAULT_END = time(23, 59)


def _instant(day: date, at: time) -> datetime:
    return datetime.combine(day, at, tzinfo=IST).astimezone(UTC)


def sync(engine: sa.Engine, scheduler: Scheduler, ceremony_id, by, now: datetime) -> None:
    with engine.begin() as conn:
        ceremony = conn.execute(
            sa.text("SELECT id, name, date, removed_at FROM ceremonies WHERE id = :id FOR UPDATE"), {"id": ceremony_id}
        ).one_or_none()
        if ceremony is None:
            return
        row = conn.execute(
            sa.text("SELECT id, starts_at, ends_at, schedule_name, schedule_state FROM hot_periods WHERE ceremony_id = :id"),
            {"id": ceremony.id},
        ).one_or_none()
        day = ceremony.date if ceremony.removed_at is None else None
        if day is None:
            if row is None:
                return
        elif row is None:
            hot_period_id = uuid.uuid4()
            conn.execute(
                sa.text(
                    "INSERT INTO hot_periods (id, name, starts_at, ends_at, ceremony_id, schedule_name, created_by, updated_by)"
                    " VALUES (:id, :name, :s, :e, :c, :schedule, :by, :by)"
                ),
                {"id": hot_period_id, "name": ceremony.name, "s": _instant(day, DEFAULT_START), "e": _instant(day, DEFAULT_END),
                 "c": ceremony.id, "schedule": f"hot-period-{hot_period_id}", "by": by.id},
            )
        else:  # the date moves; the hours of the day (default or changed) stay
            hot_period_id = row.id
            conn.execute(
                sa.text("UPDATE hot_periods SET name = :name, starts_at = :s, ends_at = :e, updated_by = :by, updated_at = now() WHERE id = :id"),
                {"id": row.id, "name": ceremony.name, "by": by.id,
                 "s": _instant(day, row.starts_at.astimezone(IST).time()), "e": _instant(day, row.ends_at.astimezone(IST).time())},
            )
    if day is not None:
        _reconcile(engine, scheduler, hot_period_id, by, now)
        logs.event("ceremony hot period synced", id=hot_period_id, ceremony=ceremony.id, by=by.id)
        return
    if row.schedule_state != "deleted":
        try:
            scheduler.delete(row.schedule_name)
        except ProviderError:  # nothing may keep running unseen: stays, switched off, for Retry and Delete
            with engine.begin() as conn:
                conn.execute(
                    sa.text("UPDATE hot_periods SET enabled = false, schedule_state = 'not_in_place', updated_by = :by, updated_at = now() WHERE id = :id"),
                    {"id": row.id, "by": by.id},
                )
            logs.event("hot period schedule failed", level="warning", id=row.id, by=by.id, code="scheduler_refused")
            return
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM hot_periods WHERE id = :id"), {"id": row.id})
    logs.event("ceremony hot period deleted", id=row.id, ceremony=ceremony.id, by=by.id)


def seed_defaults(conn: sa.Connection, namespace: uuid.UUID, by) -> None:
    """A default (on, 06:00 to 23:59, schedule not yet in place) for each dated Ceremony that has none."""
    for row in conn.execute(sa.text("SELECT id, name, date FROM ceremonies WHERE date IS NOT NULL AND removed_at IS NULL")).all():
        hot_period_id = uuid.uuid5(namespace, f"hot-period:{row.id}")
        conn.execute(
            sa.text(
                "INSERT INTO hot_periods (id, name, starts_at, ends_at, ceremony_id, schedule_name, created_by, updated_by)"
                " SELECT :id, :name, :s, :e, :c, :schedule, :by, :by WHERE EXISTS (SELECT 1 FROM users WHERE id = :by)"
                " ON CONFLICT DO NOTHING"
            ),
            {"id": hot_period_id, "name": row.name, "s": _instant(row.date, DEFAULT_START), "e": _instant(row.date, DEFAULT_END),
             "c": row.id, "schedule": f"hot-period-{hot_period_id}", "by": by},
        )
