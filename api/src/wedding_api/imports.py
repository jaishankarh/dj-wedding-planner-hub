"""Bulk Import (Spec 2.3, #142, #144): Import Batches, their dry-run preview, Apply and Cancel.

    imports = Imports(engine, households, clock)
    imports.upload(actor, data, kind)           -> batch record: `uploaded` with its sheets and fields (a one-sheet
                                                   file in the template's headings is `previewed` at once)
    imports.map(actor, batch_id, sheet, mapping) -> batch record, `previewed` (the mapping step; repeatable)
    imports.repreview(actor, batch_id)          -> batch record, previewed again with the same sheet and mapping
    imports.record(actor, batch_id)             -> batch record
    imports.past(actor)                         -> {imports: [...]} Past imports: own batches (all for the Super Admin)
    imports.preview(actor, batch_id, action, page) -> {summary, page, total, households}
    imports.apply(actor, batch_id)              -> {id, status, households_created, guests_created}
    imports.cancel(actor, batch_id)             -> {id, status}

The pipeline is sheet reader -> column mapper -> normalizer -> (matcher) -> planner -> applier, each in
its own module (`import_sheet`, `import_mapper`, `import_normalise`, `import_match`, `import_plan`);
this module stores the planned Households while the batch is `previewed` and applies them. The
uploaded bytes are parsed in memory and never stored; the parsed sheets (plain strings) are kept in
`import_batch_sheets` only so the mapping can be chosen or changed. Sheets and preview rows are deleted on apply, cancel and
expiry (24 hours, done lazily at the start of every call). Apply writes through the Households
service on one connection, so it is one transaction: all or nothing.

Access: the uploader reads and applies their own batch; the Super Admin may read anyone's but applies
or cancels only their own (`NotYours`, the fixed 403); another person's batch is `NotFound` (404), so ids
confirm nothing. Nothing here logs; the route layer logs ids and counts only (ADR-021).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

import sqlalchemy as sa

from . import planning_settings
from .age_groups import first_ceremony_date
from .households import WEDDING_TZ, Conflict, Households, Invalid, NeedsEnterRsvps, NotFound as HouseholdNotFound
from .import_mapper import (
    InvalidMapping,
    ImportField,
    apply_mapping,
    check_mapping,
    field_list,
    headings_key,
    headings_to_mapping,
    is_template,
    mapping_to_headings,
    suggest_mapping,
)
from .import_match import match_existing, snapshot
from .import_normalise import normalise_row
from .import_plan import ACTIONS, plan, reconcile, summarise
from .import_sheet import Sheet, SheetRefused, read_workbook
from .permissions import SUPER_ADMIN

EXPIRY = timedelta(hours=24)
PAGE_SIZE = 50
HOW = "family_list"
FILE_NAME_MAX = 120
PAST_MAX = 200


class NotFound(Exception):
    pass


class NotYours(Exception):
    """The Super Admin tried to apply or cancel a batch that isn't theirs (the fixed 403)."""


class InvalidFile(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class NotPreviewed(Conflict):
    def __init__(self, status: str):
        super().__init__("not_previewed", status=status)


class ApplyFailed(Conflict):
    def __init__(self):
        super().__init__("apply_failed")


class StalePreview(Conflict):
    """The guest list changed since the preview was made: nothing is written, the uploader re-previews."""

    def __init__(self):
        super().__init__("stale_preview")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _record(row) -> dict:
    return {
        "id": str(row.id), "status": row.status, "file_kind": row.file_kind, "uploaded_by": str(row.uploaded_by),
        "created_at": _iso(row.created_at), "applied_at": _iso(row.applied_at), "summary": row.summary,
    }


class Imports:
    def __init__(self, engine: sa.Engine, households: Households, clock: Callable[[], datetime]):
        self._engine = engine
        self._households = households
        self._clock = clock

    # --- writes ---------------------------------------------------------------------------------

    def upload(self, actor, data: bytes, kind: str, may_enter_ages: bool = True, file_name: str | None = None) -> dict:
        """Read the file and keep its sheets (as plain strings) for the mapping step. A one-sheet file in the
        template's own headings goes straight to the preview; anything else waits for `map`."""
        try:
            sheets = read_workbook(data, kind).sheets
        except SheetRefused as exc:
            raise InvalidFile(exc.reason) from None
        now = self._clock()
        batch_id = uuid.uuid4()
        self._sweep()
        with self._engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO import_batches (id, uploaded_by, file_kind, file_name, status, summary, created_at, expires_at)"
                    " VALUES (:id, :by, :kind, :file_name, 'uploaded', CAST('{}' AS jsonb), :now, :expires)"
                ),
                {"id": batch_id, "by": actor.id, "kind": kind, "file_name": (file_name or "").strip()[:FILE_NAME_MAX] or None, "now": now, "expires": now + EXPIRY},
            )
            for seq, sheet in enumerate(sheets):
                conn.execute(
                    sa.text(
                        "INSERT INTO import_batch_sheets (batch_id, seq, name, hidden, problem, headings, row_numbers, cells)"
                        " VALUES (:batch, :seq, :name, :hidden, :problem, CAST(:headings AS jsonb), CAST(:numbers AS jsonb), CAST(:cells AS jsonb))"
                    ),
                    {
                        "batch": batch_id, "seq": seq, "name": sheet.name, "hidden": sheet.hidden, "problem": sheet.problem,
                        "headings": json.dumps(sheet.headings), "numbers": json.dumps(sheet.row_numbers), "cells": json.dumps(sheet.rows),
                    },
                )
            if len(sheets) == 1 and not sheets[0].problem and is_template(sheets[0].headings):
                self._preview_sheet(conn, batch_id, sheets[0], suggest_mapping(sheets[0].headings), now, may_enter_ages)
        return self.record(actor, batch_id)

    def map(self, actor, batch_id: uuid.UUID, sheet_name: str | None, raw_mapping: object, may_enter_ages: bool = True) -> dict:
        """The mapping step: the chosen sheet and `{field: column}` become the preview (replacing an earlier one)."""
        now = self._clock()
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True, lock=True)
            if row.status not in ("uploaded", "previewed"):
                raise NotPreviewed(row.status)
            sheets = self._sheets(conn, batch_id)
            if sheet_name is None:
                if len(sheets) > 1:
                    raise Invalid({"sheet": "required"})
                chosen = sheets[0]
            else:
                chosen = next((s for s in sheets if s.name == sheet_name), None)
                if chosen is None:
                    raise Invalid({"sheet": "unknown_sheet"})
            if chosen.problem:
                raise InvalidFile(chosen.problem)
            try:
                mapping = check_mapping(raw_mapping, len(chosen.headings))
            except InvalidMapping as exc:
                raise Invalid(exc.fields) from None
            self._preview_sheet(conn, batch_id, chosen, mapping, now, may_enter_ages)
            conn.execute(
                sa.text(
                    "INSERT INTO import_mappings (uploaded_by, headings_key, mapping, updated_at)"
                    " VALUES (:by, :key, CAST(:mapping AS jsonb), :now)"
                    " ON CONFLICT (uploaded_by, headings_key) DO UPDATE SET mapping = EXCLUDED.mapping, updated_at = EXCLUDED.updated_at"
                ),
                {"by": actor.id, "key": headings_key(chosen.headings), "mapping": json.dumps(mapping_to_headings(mapping, chosen.headings)), "now": now},
            )
        return self.record(actor, batch_id)

    def repreview(self, actor, batch_id: uuid.UUID, may_enter_ages: bool = True) -> dict:
        """Run the preview again with the sheet and mapping the batch already has (after `stale_preview`)."""
        now = self._clock()
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True, lock=True)
            self._need_previewed(row)
            sheet = next((s for s in self._sheets(conn, batch_id) if s.name == row.sheet_name), None)
            if sheet is None or row.mapping is None:
                raise NotPreviewed(row.status)
            self._preview_sheet(conn, batch_id, sheet, headings_to_mapping(row.mapping, sheet.headings), now, may_enter_ages)
        return self.record(actor, batch_id)

    def _preview_sheet(self, conn: sa.Connection, batch_id: uuid.UUID, sheet: Sheet, mapping: dict[ImportField, int], now: datetime, may_enter_ages: bool = True) -> None:
        """Normalize and plan the chosen sheet through the mapping and store the preview rows, replacing any earlier."""
        today = now.astimezone(WEDDING_TZ).date()
        rows = [
            (number, normalise_row(apply_mapping(cells, mapping), today, may_enter_ages))
            for number, cells in zip(sheet.row_numbers, sheet.rows, strict=True)
        ]
        size_cap, edges, reference = planning_settings.size_cap(conn), planning_settings.bands(conn), first_ceremony_date(conn, today)
        planned = plan(rows, size_cap, edges, reference)
        reconcile(planned, match_existing(conn, planned), size_cap, edges, reference, may_enter_ages)
        conn.execute(sa.text("DELETE FROM import_batch_rows WHERE batch_id = :id"), {"id": batch_id})
        for seq, household in enumerate(planned):
            conn.execute(
                sa.text(
                    "INSERT INTO import_batch_rows (batch_id, seq, action, payload)"
                    " VALUES (:batch, :seq, :action, CAST(:payload AS jsonb))"
                ),
                {"batch": batch_id, "seq": seq, "action": household["action"], "payload": json.dumps(household)},
            )
        conn.execute(
            sa.text(
                "UPDATE import_batches SET status = 'previewed', summary = CAST(:summary AS jsonb), sheet_name = :sheet,"
                " mapping = CAST(:mapping AS jsonb), fingerprint = :fingerprint WHERE id = :id"
            ),
            {
                "id": batch_id, "summary": json.dumps(summarise(planned)), "sheet": sheet.name,
                "mapping": json.dumps(mapping_to_headings(mapping, sheet.headings)), "fingerprint": snapshot(conn, [h["key"] for h in planned]),
            },
        )

    def cancel(self, actor, batch_id: uuid.UUID) -> dict:
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True)
            if row.status != "uploaded":
                self._need_previewed(row)
            self._delete_content(conn, batch_id)
            conn.execute(sa.text("UPDATE import_batches SET status = 'cancelled' WHERE id = :id"), {"id": batch_id})
        return {"id": str(batch_id), "status": "cancelled"}

    def apply(self, actor, batch_id: uuid.UUID, may_enter_ages: bool = True) -> dict:
        """Write the Create and Update Households through the Households service on one connection (one
        transaction: all or nothing). First recompute the fingerprint of what the preview depended on; if the
        guest list changed since, raise `StalePreview` and write nothing."""
        now = self._clock()
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True, lock=True)
            self._need_previewed(row)
            payloads = conn.execute(
                sa.text("SELECT payload FROM import_batch_rows WHERE batch_id = :id ORDER BY seq"), {"id": batch_id}
            ).scalars().all()
            if row.fingerprint is None or snapshot(conn, [h["key"] for h in payloads], lock=True) != row.fingerprint:
                raise StalePreview
            counts = {"households_created": 0, "households_updated": 0, "guests_created": 0, "guests_updated": 0}
            try:
                for household in payloads:
                    if household["action"] == "create":
                        self._households.create_on(conn, actor.id, self._body(household), enter_rsvps=may_enter_ages)
                        counts["households_created"] += 1
                        counts["guests_created"] += len(household["guests"])
                    elif household["action"] == "update":
                        self._update(conn, actor, household, may_enter_ages, counts)
            except (Invalid, Conflict, NeedsEnterRsvps, HouseholdNotFound):
                raise ApplyFailed from None  # leaving the block rolls everything back
            self._delete_content(conn, batch_id)
            conn.execute(
                sa.text(
                    "UPDATE import_batches SET status = 'applied', applied_at = :now,"
                    " summary = summary || CAST(:applied AS jsonb) WHERE id = :id"
                ),
                {"id": batch_id, "now": now, "applied": json.dumps({"applied": counts})},
            )
        return {"id": str(batch_id), "status": "applied", **counts}

    def _update(self, conn: sa.Connection, actor, household: dict, enter_rsvps: bool, counts: dict) -> None:
        """One matched Household: its changed fields, new Contacts and Guests, each through the Households service."""
        target, changes = uuid.UUID(household["match"]["id"]), household["changes"]
        if changes["household"]:
            self._households.update_on(conn, actor.id, target, {"how": HOW, **{k: v[1] for k, v in changes["household"].items()}})
        for contact in changes["contacts"]:
            body = {k: v for k, v in contact.items() if k in ("kind", "value", "address_lines", "city", "postal_code", "country")}
            self._households.add_contact_on(conn, actor.id, target, {"how": HOW, **body})
        for guest in changes["guests"]:
            values = {k: v[1] for k, v in guest["changes"].items()}
            if guest["action"] == "create":
                self._households.add_guest_on(conn, actor.id, target, {"how": HOW, **values}, enter_rsvps)
                counts["guests_created"] += 1
            else:
                values = {k: v for k, v in values.items() if not (k == "stated_age" and v is None)}  # a birth date clears the age itself
                self._households.update_guest_on(conn, actor.id, target, uuid.UUID(guest["id"]), {"how": HOW, **values}, enter_rsvps)
                counts["guests_updated"] += 1
        counts["households_updated"] += 1

    @staticmethod
    def _body(household: dict) -> dict:
        """The Households service's create body for one planned Household."""
        return {
            "name": household["name"],
            "default_side": household["default_side"],
            "preferred_channel": household["preferred_channel"],
            "preferred_language": household["preferred_language"],
            "how": HOW,
            "guests": [
                {k: g[k] for k in ("name", "side", "diet", "food_needs", "access_needs", "birth_date", "stated_age")}
                for g in household["guests"]
            ],
            "contacts": [
                {k: v for k, v in c.items() if k in ("kind", "value", "address_lines", "city", "postal_code", "country")}
                for c in household["contacts"]
            ],
        }

    # --- reads ----------------------------------------------------------------------------------

    def record(self, actor, batch_id: uuid.UUID) -> dict:
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id)
            record = _record(row)
            if row.status == "uploaded":
                record["fields"] = field_list()
                record["sheets"] = self._sheets_view(conn, actor, batch_id)
            return record

    def past(self, actor) -> dict:
        """Past imports: the caller's own batches, newest first (all of them for the Super Admin). Counts and
        who, when and the file name only; never a row's content."""
        self._sweep()
        where = "" if actor.role == SUPER_ADMIN else "WHERE b.uploaded_by = :by"
        with self._engine.begin() as conn:
            found = conn.execute(
                sa.text(
                    "SELECT b.id, b.status, b.file_kind, b.file_name, b.uploaded_by, u.name AS uploader, b.summary, b.created_at, b.applied_at"
                    f" FROM import_batches b JOIN users u ON u.id = b.uploaded_by {where} ORDER BY b.created_at DESC, b.id LIMIT :limit"
                ),
                {"by": actor.id, "limit": PAST_MAX},
            ).all()
        return {
            "imports": [
                {
                    "id": str(r.id), "status": r.status, "file_kind": r.file_kind, "file_name": r.file_name,
                    "uploaded_by": {"id": str(r.uploaded_by), "name": r.uploader}, "summary": r.summary,
                    "created_at": _iso(r.created_at), "applied_at": _iso(r.applied_at),
                }
                for r in found
            ]
        }

    def preview(self, actor, batch_id: uuid.UUID, action: str | None = None, page: int = 1) -> dict:
        if action is not None and action not in ACTIONS:
            raise Invalid({"action": "invalid_action"})
        if page < 1:
            raise Invalid({"page": "invalid_page"})
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id)
            self._need_previewed(row)
            where, params = "batch_id = :id", {"id": batch_id}
            if action:
                where, params = where + " AND action = :action", {**params, "action": action}
            total = conn.execute(sa.text(f"SELECT count(*) FROM import_batch_rows WHERE {where}"), params).scalar_one()
            found = conn.execute(
                sa.text(
                    f"SELECT payload FROM import_batch_rows WHERE {where}"
                    " ORDER BY (action <> 'error'), seq LIMIT :limit OFFSET :offset"
                ),
                {**params, "limit": PAGE_SIZE, "offset": (page - 1) * PAGE_SIZE},
            ).scalars().all()
        return {
            "id": str(batch_id), "status": row.status, "summary": row.summary, "page": page, "page_size": PAGE_SIZE,
            "total": total, "households": [{k: v for k, v in h.items() if k != "key"} for h in found],
        }

    # --- internals ------------------------------------------------------------------------------

    def _sweep(self) -> None:
        """Previews not applied within 24 hours expire and their rows are deleted. Runs at the start of every
        call, in its own transaction so that a refusal later in the call doesn't undo it."""
        now = self._clock()
        with self._engine.begin() as conn:
            self._expire(conn, now)

    @staticmethod
    def _expire(conn: sa.Connection, now: datetime) -> None:
        stale = "(SELECT id FROM import_batches WHERE status IN ('uploaded', 'previewed') AND expires_at <= :now)"
        conn.execute(sa.text(f"DELETE FROM import_batch_rows WHERE batch_id IN {stale}"), {"now": now})
        conn.execute(sa.text(f"DELETE FROM import_batch_sheets WHERE batch_id IN {stale}"), {"now": now})
        conn.execute(
            sa.text("UPDATE import_batches SET status = 'expired' WHERE status IN ('uploaded', 'previewed') AND expires_at <= :now"),
            {"now": now},
        )

    @staticmethod
    def _delete_content(conn: sa.Connection, batch_id: uuid.UUID) -> None:
        """The preview rows and the uploaded sheets: gone on apply, cancel and expiry."""
        conn.execute(sa.text("DELETE FROM import_batch_rows WHERE batch_id = :id"), {"id": batch_id})
        conn.execute(sa.text("DELETE FROM import_batch_sheets WHERE batch_id = :id"), {"id": batch_id})

    @staticmethod
    def _sheets(conn: sa.Connection, batch_id: uuid.UUID) -> list[Sheet]:
        found = conn.execute(
            sa.text("SELECT name, hidden, problem, headings, row_numbers, cells FROM import_batch_sheets WHERE batch_id = :id ORDER BY seq"),
            {"id": batch_id},
        ).all()
        return [Sheet(name=r.name, hidden=r.hidden, problem=r.problem, headings=r.headings, row_numbers=r.row_numbers, rows=r.cells) for r in found]

    def _sheets_view(self, conn: sa.Connection, actor, batch_id: uuid.UUID) -> list[dict]:
        """What the sheet-choice and mapping screens need: headings, counts, a three-row sample, the suggested
        mapping (the uploader's remembered one for these exact headings, else from the synonyms)."""
        saved = {
            r.headings_key: r.mapping
            for r in conn.execute(sa.text("SELECT headings_key, mapping FROM import_mappings WHERE uploaded_by = :by"), {"by": actor.id})
        }
        out = []
        for sheet in self._sheets(conn, batch_id):
            remembered = saved.get(headings_key(sheet.headings)) if sheet.headings else None
            mapping = headings_to_mapping(remembered, sheet.headings) if remembered else suggest_mapping(sheet.headings)
            out.append(
                {
                    "name": sheet.name, "hidden": sheet.hidden, "problem": sheet.problem, "headings": sheet.headings,
                    "rows": len(sheet.rows), "sample": sheet.rows[:3], "from_saved": bool(remembered),
                    "suggested": {f.value: i for f, i in mapping.items()},
                }
            )
        return out

    @staticmethod
    def _load(conn: sa.Connection, actor, batch_id: uuid.UUID, write: bool = False, lock: bool = False):
        row = conn.execute(
            sa.text(
                "SELECT id, uploaded_by, file_kind, status, summary, created_at, applied_at, fingerprint, sheet_name, mapping FROM import_batches WHERE id = :id"
                + (" FOR UPDATE" if lock else "")
            ),
            {"id": batch_id},
        ).one_or_none()
        if row is None:
            raise NotFound
        if row.uploaded_by != actor.id:
            if actor.role != SUPER_ADMIN:
                raise NotFound
            if write:
                raise NotYours
        return row

    @staticmethod
    def _need_previewed(row) -> None:
        if row.status != "previewed":
            raise NotPreviewed(row.status)
