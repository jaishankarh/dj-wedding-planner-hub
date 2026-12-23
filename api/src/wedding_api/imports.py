"""Bulk Import (Spec 2.3, #142, #144): Import Batches, their dry-run preview, Apply and Cancel.

    imports = Imports(engine, households, clock)
    imports.upload(actor, data, kind)           -> batch record: `uploaded` with its sheets and fields (a one-sheet
                                                   file in the template's headings is `previewed` at once)
    imports.map(actor, batch_id, data, sheet, mapping) -> batch record, `previewed` (the mapping step: the file is
                                                   sent again; repeatable)
    imports.repreview(actor, batch_id)          -> batch record, previewed again with the same sheet and mapping
    imports.record(actor, batch_id)             -> batch record
    imports.past(actor)                         -> {imports: [...]} Past imports: own batches (all for the Super Admin)
    imports.preview(actor, batch_id, action, page) -> {summary, page, total, households}
    imports.apply(actor, batch_id)              -> {id, status, households_created, households_proposed, ...}
    imports.cancel(actor, batch_id)             -> {id, status}

The pipeline is sheet reader -> column mapper -> normalizer -> proposers -> matcher -> planner -> applier, each in
its own module (`import_sheet`, `import_mapper`, `import_normalise`, `import_proposers`, `import_match`, `import_plan`);
this module stores the planned Households while the batch is `previewed` and applies them. The
uploaded bytes are parsed in memory and never stored. An upload keeps only each sheet's metadata (name,
hidden, problem, headings, row count: no cell) and the file's SHA-256; the mapping step takes the file
again, checks it is the same file and keeps only the mapped columns' values (`import_batches.mapped`),
so an unmapped column (a Health column, say) is never stored (ADR-023). Mapped values and preview rows
are deleted on apply, cancel and expiry (24 hours, swept at the start of every call and by the
`expire-imports` ops command). Apply writes through the Households service (accepted Households) and the
Planning service (proposing, merging, accepting: Spec 2.2's rules hold) on one connection, so it is one
transaction: all or nothing, and every history row it writes carries the batch id (`import_batch_id`).

Access: the uploader reads and applies their own batch; the Super Admin (`_sees_all`, the one place this
module looks at a Role: Super Admin Override is not a Permission) may read anyone's but applies
or cancels only their own (`NotYours`, the fixed 403); another person's batch is `NotFound` (404), so ids
confirm nothing. Nothing here logs; the route layer logs ids and counts only (ADR-021).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

import sqlalchemy as sa

from . import planning_settings
from .access import Access
from .age_groups import first_ceremony_date
from .households import WEDDING_TZ, Conflict, Households, Invalid, NeedsEnterRsvps, NotFound as HouseholdNotFound
from .import_mapper import (
    InvalidMapping,
    ImportField,
    check_mapping,
    field_list,
    headings_key,
    headings_to_mapping,
    is_health_heading,
    is_template,
    mapping_to_headings,
    suggest_mapping,
)
from .import_match import match_existing, snapshot
from .import_normalise import normalise_row
from .import_plan import ACTIONS, PRIVATE, decide, name_proposers, plan, reconcile, summarise
from .import_proposers import resolve
from .import_sheet import Sheet, SheetRefused, read_workbook
from .permissions import SUPER_ADMIN
from .planning import Planning

# Batch statuses: the only spellings used in Python (the SQL check constraint lists the same five).
UPLOADED, PREVIEWED, APPLIED, CANCELLED, EXPIRED = "uploaded", "previewed", "applied", "cancelled", "expired"
OPEN = (UPLOADED, PREVIEWED)  # not applied, cancelled or expired yet: still holds content, still expires

EXPIRY = timedelta(hours=24)
PAGE_SIZE = 50
HOW_FAMILY_LIST = "family_list"  # Spec 2.1's `how` for details that came from a family list
HOW_PROPOSED = "bulk_import"  # Spec 2.2's `proposals.how` for a Household an import proposed
SAMPLE_ROWS = 3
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


def _sees_all(actor) -> bool:
    """Whether the caller may read every uploader's batches (the Super Admin)."""
    return actor.role == SUPER_ADMIN


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _record(row) -> dict:
    return {
        "id": str(row.id), "status": row.status, "file_kind": row.file_kind, "uploaded_by": str(row.uploaded_by),
        "created_at": _iso(row.created_at), "applied_at": _iso(row.applied_at), "summary": row.summary,
    }


def _mapped(sheet: Sheet, mapping: dict[ImportField, int]) -> dict:
    """The sheet's rows cut down to the mapped columns: `{numbers, rows: [{field key: cell}]}`. Nothing else
    of the file is kept."""
    return {
        "numbers": sheet.row_numbers,
        "rows": [{f.value: cells[i] for f, i in mapping.items()} for cells in sheet.rows],
    }


def _sample(sheet: Sheet) -> list[list[str]]:
    """The first rows for the mapping screen, with the cells of any health-headed column blanked."""
    hidden = [is_health_heading(h) for h in sheet.headings]
    return [["" if hidden[i] else cell for i, cell in enumerate(cells)] for cells in sheet.rows[:SAMPLE_ROWS]]


def _contact_body(contact: dict) -> dict:
    return {k: v for k, v in contact.items() if k in ("kind", "value", "address_lines", "city", "postal_code", "country")}


def _guest_count(conn: sa.Connection, household_id: str | None) -> int:
    return conn.execute(
        sa.text("SELECT count(*) FROM guests WHERE household_id = CAST(:id AS uuid) AND removed_at IS NULL"), {"id": household_id}
    ).scalar_one()


def _without_cleared_age(values: dict) -> dict:
    """A Guest's changed values for the services: a birth date clears the stated age itself."""
    return {k: v for k, v in values.items() if not (k == "stated_age" and v is None)}


def _emails(planned: list[dict]) -> set[str]:
    return {h["proposer"]["email"] for h in planned if h["proposer"]}


class Imports:
    def __init__(self, engine: sa.Engine, households: Households, clock: Callable[[], datetime]):
        self._engine = engine
        self._households = households
        self._clock = clock
        self._planning = Planning(engine, clock)
        self._access = Access(engine)  # the one staff access check: whose Households an import may match

    # --- writes ---------------------------------------------------------------------------------

    def upload(self, actor, data: bytes, kind: str, may_enter_ages: bool = True, file_name: str | None = None) -> dict:
        """Read the file and keep each sheet's metadata (no cell) and the file's SHA-256. A one-sheet file in the
        template's own headings goes straight to the preview; anything else waits for `map`, which takes the
        file again. The response carries a three-row sample per sheet (health columns blank), read from memory
        and not kept."""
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
                    "INSERT INTO import_batches (id, uploaded_by, file_kind, file_name, file_sha256, status, summary, created_at, expires_at)"
                    " VALUES (:id, :by, :kind, :file_name, :sha, :status, CAST('{}' AS jsonb), :now, :expires)"
                ),
                {
                    "id": batch_id, "by": actor.id, "kind": kind, "file_name": (file_name or "").strip()[:FILE_NAME_MAX] or None,
                    "sha": hashlib.sha256(data).hexdigest(), "status": UPLOADED, "now": now, "expires": now + EXPIRY,
                },
            )
            for seq, sheet in enumerate(sheets):
                conn.execute(  # `cells` stays `[]`: no cell of the file is stored here
                    sa.text(
                        "INSERT INTO import_batch_sheets (batch_id, seq, name, hidden, problem, headings, row_numbers, cells)"
                        " VALUES (:batch, :seq, :name, :hidden, :problem, CAST(:headings AS jsonb), CAST(:numbers AS jsonb), CAST('[]' AS jsonb))"
                    ),
                    {
                        "batch": batch_id, "seq": seq, "name": sheet.name, "hidden": sheet.hidden, "problem": sheet.problem,
                        "headings": json.dumps(sheet.headings), "numbers": json.dumps(sheet.row_numbers),
                    },
                )
            if len(sheets) == 1 and not sheets[0].problem and is_template(sheets[0].headings):
                mapping = suggest_mapping(sheets[0].headings)
                self._preview(conn, actor, batch_id, _mapped(sheets[0], mapping), now, may_enter_ages)
                self._remember(conn, batch_id, sheets[0], mapping)
        return self.record(actor, batch_id, samples={s.name: _sample(s) for s in sheets})

    def map(
        self, actor, batch_id: uuid.UUID, data: bytes, sheet_name: str | None, raw_mapping: object, may_enter_ages: bool = True,
    ) -> dict:
        """The mapping step: the file again (it must be the one uploaded), the chosen sheet and `{field: column}`
        become the preview (replacing an earlier one). Only the mapped columns' values are kept."""
        now = self._clock()
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True, lock=True)
            if row.status not in OPEN:
                raise NotPreviewed(row.status)
            if row.file_sha256 is None or hashlib.sha256(data).hexdigest() != row.file_sha256:
                raise InvalidFile("different_file")
            try:
                sheets = read_workbook(data, row.file_kind).sheets
            except SheetRefused as exc:
                raise InvalidFile(exc.reason) from None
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
            self._preview(conn, actor, batch_id, _mapped(chosen, mapping), now, may_enter_ages)
            self._remember(conn, batch_id, chosen, mapping)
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
        """Run the preview again from the mapped values the batch already holds (after `stale_preview`)."""
        now = self._clock()
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True, lock=True)
            self._need_previewed(row)
            if row.mapped is None:
                raise NotPreviewed(row.status)
            self._preview(conn, actor, batch_id, row.mapped, now, may_enter_ages)
        return self.record(actor, batch_id)

    def _preview(self, conn: sa.Connection, actor, batch_id: uuid.UUID, mapped: dict, now: datetime, may_enter_ages: bool = True) -> None:
        """Normalize and plan the mapped rows and store the preview rows, replacing any earlier."""
        today = now.astimezone(WEDDING_TZ).date()
        rows = [
            (number, normalise_row({f: cells.get(f.value, "") for f in ImportField}, today, may_enter_ages))
            for number, cells in zip(mapped["numbers"], mapped["rows"], strict=True)
        ]
        size_cap, edges, reference = planning_settings.size_cap(conn), planning_settings.bands(conn), first_ceremony_date(conn, today)
        planned = plan(rows, size_cap, edges, reference)
        accept = self._access.accept_reach(actor)  # Spec 2.2's "may accept for" rule, for the uploader
        proposers = resolve(conn, self._access, accept, _emails(planned))
        name_proposers(planned, proposers)
        reach = self._access.reach(actor, "manage_households")  # Spec 2.2: only Households the uploader may change
        reconcile(planned, match_existing(conn, planned, reach, accept, str(actor.id)), size_cap, edges, reference, may_enter_ages)
        decide(planned, proposers, size_cap, str(actor.id))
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
                "UPDATE import_batches SET status = :status, summary = CAST(:summary AS jsonb), mapped = CAST(:mapped AS jsonb),"
                " fingerprint = :fingerprint WHERE id = :id"
            ),
            {
                "id": batch_id, "status": PREVIEWED, "summary": json.dumps(summarise(planned)), "mapped": json.dumps(mapped),
                "fingerprint": snapshot(conn, planned, proposers),
            },
        )

    @staticmethod
    def _remember(conn: sa.Connection, batch_id: uuid.UUID, sheet: Sheet, mapping: dict[ImportField, int]) -> None:
        """Which sheet and which columns (by heading text) the preview used."""
        conn.execute(
            sa.text("UPDATE import_batches SET sheet_name = :sheet, mapping = CAST(:mapping AS jsonb) WHERE id = :id"),
            {"id": batch_id, "sheet": sheet.name, "mapping": json.dumps(mapping_to_headings(mapping, sheet.headings))},
        )

    def cancel(self, actor, batch_id: uuid.UUID) -> dict:
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True)
            if row.status != UPLOADED:
                self._need_previewed(row)
            self._delete_content(conn, batch_id)
            conn.execute(sa.text("UPDATE import_batches SET status = :status WHERE id = :id"), {"id": batch_id, "status": CANCELLED})
        return {"id": str(batch_id), "status": CANCELLED}

    def apply(self, actor, batch_id: uuid.UUID, may_enter_ages: bool = True) -> dict:
        """Write the Create and Update Households through the Households and Planning services on one connection (one
        transaction: all or nothing). Waiting proposals are edited first, then rows merge into them, and Households are
        accepted last, so a merge never meets one that this Apply has just accepted. First recompute the fingerprint of what the preview depended on; if the
        guest list changed since, raise `StalePreview` and write nothing."""
        now = self._clock()
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id, write=True, lock=True)
            self._need_previewed(row)
            payloads = conn.execute(
                sa.text("SELECT payload FROM import_batch_rows WHERE batch_id = :id ORDER BY seq"), {"id": batch_id}
            ).scalars().all()
            if any("route" not in h for h in payloads):  # previewed by a version before proposers (#146)
                raise StalePreview
            accept = self._access.accept_reach(actor)
            proposers = resolve(conn, self._access, accept, _emails(payloads), lock=True)
            if row.fingerprint is None or snapshot(conn, payloads, proposers, lock=True) != row.fingerprint:
                raise StalePreview
            counts = {"households_created": 0, "households_proposed": 0, "households_updated": 0, "guests_created": 0, "guests_updated": 0}
            writes = [h for h in payloads if h["action"] in ("create", "update")]
            try:
                with self._households.history_source(conn, batch_id):  # every history row below says which batch it came from
                    decided = []
                    for household in sorted(writes, key=lambda h: h["route"] == "merge"):  # stable: sheet order otherwise
                        written = self._write(conn, actor, household, may_enter_ages, accept, counts)
                        if household["accepts"]:
                            decided.append((written, household["proposer"]["id"]))
                    for household_id, proposer_id in decided:
                        self._planning.accept_on(conn, actor.id, household_id, {"proposer_id": proposer_id}, accept)
            except (Invalid, Conflict, NeedsEnterRsvps, HouseholdNotFound):
                raise ApplyFailed from None  # leaving the block rolls everything back
            self._delete_content(conn, batch_id)
            conn.execute(
                sa.text(
                    "UPDATE import_batches SET status = :status, applied_at = :now,"
                    " summary = summary || CAST(:applied AS jsonb) WHERE id = :id"
                ),
                {"id": batch_id, "status": APPLIED, "now": now, "applied": json.dumps({"applied": counts})},
            )
        return {"id": str(batch_id), "status": APPLIED, **counts}

    def _write(self, conn: sa.Connection, actor, household: dict, enter_rsvps: bool, accept, counts: dict) -> uuid.UUID:
        """One Create or Update Household, by its `route`; returns the Household written."""
        route, changes = household["route"], household.get("changes")
        if route == "household":
            self._update(conn, actor, household, enter_rsvps, counts)
            return uuid.UUID(household["targets"][0])
        proposer = uuid.UUID(household["proposer"]["id"])
        if route == "proposal":
            target = uuid.UUID(household["targets"][0])
            guests = [(g, {k: v[1] for k, v in g["changes"].items()}) for g in changes["guests"]]
            body = {
                **{k: v[1] for k, v in changes["household"].items()},
                "add_contacts": [_contact_body(c) for c in changes["contacts"]],
                "add_guests": [values for g, values in guests if g["action"] == "create"],
                "update_guests": [{"id": g["id"], **_without_cleared_age(values)} for g, values in guests if g["action"] == "update"],
            }
            if any(body.values()):  # else only its status changes
                scope = None if proposer == actor.id else accept  # their own proposal, or as the acceptor of someone else's
                self._planning.edit_on(conn, actor.id, target, body, enter_rsvps, scope, on_behalf_of=proposer, entered=HOW_FAMILY_LIST)
            counts["households_updated"] += 1
            counts["guests_created"] += len(body["add_guests"])
            counts["guests_updated"] += len(body["update_guests"])
            return target
        into = household.get("targets", [None])[0]
        before = _guest_count(conn, into)
        written, merged = self._planning.propose_on(
            conn, actor.id, proposer, self._body(household), enter_rsvps, HOW_PROPOSED, entered=HOW_FAMILY_LIST,
            matches=[uuid.UUID(t) for t in household.get("targets", [])], contact_required=not household["accepts"],
        )
        if merged:
            counts["households_updated"] += 1
            counts["guests_created"] += _guest_count(conn, into) - before  # not the preview's list: some were there already
        else:
            counts["households_created"] += 1
            counts["households_proposed"] += 0 if household["accepts"] else 1
            counts["guests_created"] += len(household["guests"])
        return written

    def _update(self, conn: sa.Connection, actor, household: dict, enter_rsvps: bool, counts: dict) -> None:
        """One matched Household: its changed fields, new Contacts and Guests, each through the Households service."""
        target, changes = uuid.UUID(household["targets"][0]), household["changes"]
        if changes["household"]:
            self._households.update_on(conn, actor.id, target, {"how": HOW_FAMILY_LIST, **{k: v[1] for k, v in changes["household"].items()}})
        for contact in changes["contacts"]:
            self._households.add_contact_on(conn, actor.id, target, {"how": HOW_FAMILY_LIST, **_contact_body(contact)})
        for guest in changes["guests"]:
            values = {k: v[1] for k, v in guest["changes"].items()}
            if guest["action"] == "create":
                self._households.add_guest_on(conn, actor.id, target, {"how": HOW_FAMILY_LIST, **values}, enter_rsvps)
                counts["guests_created"] += 1
            else:
                values = _without_cleared_age(values)
                self._households.update_guest_on(conn, actor.id, target, uuid.UUID(guest["id"]), {"how": HOW_FAMILY_LIST, **values}, enter_rsvps)
                counts["guests_updated"] += 1
        counts["households_updated"] += 1

    @staticmethod
    def _body(household: dict) -> dict:
        """The proposal body (Spec 2.2) for one planned Household."""
        return {
            "name": household["name"],
            "default_side": household["default_side"],
            "preferred_channel": household["preferred_channel"],
            "preferred_language": household["preferred_language"],
            "guests": [
                {k: g[k] for k in ("name", "side", "diet", "food_needs", "access_needs", "birth_date", "stated_age")}
                for g in household["guests"]
            ],
            "contacts": [_contact_body(c) for c in household["contacts"]],
        }

    # --- reads ----------------------------------------------------------------------------------

    def record(self, actor, batch_id: uuid.UUID, samples: dict[str, list[list[str]]] | None = None) -> dict:
        """The batch record. `samples` ({sheet name: rows}) is only passed by `upload`: the cells are not kept."""
        self._sweep()
        with self._engine.begin() as conn:
            row = self._load(conn, actor, batch_id)
            record = _record(row)
            if row.status == UPLOADED:
                record["fields"] = field_list()
                record["sheets"] = self._sheets_view(conn, actor, batch_id, samples or {})
            return record

    def past(self, actor) -> dict:
        """Past imports: the caller's own batches, newest first (all of them for the Super Admin). Counts and
        who, when and the file name only; never a row's content."""
        self._sweep()
        where = "" if _sees_all(actor) else "WHERE b.uploaded_by = :by"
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
            "total": total, "households": [{k: v for k, v in h.items() if k not in PRIVATE} for h in found],
        }

    # --- internals ------------------------------------------------------------------------------

    def _sweep(self) -> None:
        """Previews not applied within 24 hours expire and their rows are deleted. Runs at the start of every
        call, in its own transaction so that a refusal later in the call doesn't undo it."""
        self.expire()

    def expire(self) -> dict:
        """The sweep on its own (the `expire-imports` ops command): how many batches expired just now."""
        now = self._clock()
        with self._engine.begin() as conn:
            return {"expired": self._expire(conn, now)}

    @staticmethod
    def _expire(conn: sa.Connection, now: datetime) -> int:
        stale = "(SELECT id FROM import_batches WHERE status = ANY(:open) AND expires_at <= :now)"
        params = {"open": list(OPEN), "now": now}
        conn.execute(sa.text(f"DELETE FROM import_batch_rows WHERE batch_id IN {stale}"), params)
        conn.execute(sa.text(f"DELETE FROM import_batch_sheets WHERE batch_id IN {stale}"), params)
        return conn.execute(
            sa.text(
                "UPDATE import_batches SET status = :expired, mapped = NULL WHERE status = ANY(:open) AND expires_at <= :now"
            ),
            {**params, "expired": EXPIRED},
        ).rowcount

    @staticmethod
    def _delete_content(conn: sa.Connection, batch_id: uuid.UUID) -> None:
        """The preview rows, the sheet metadata and the mapped values: gone on apply, cancel and expiry."""
        conn.execute(sa.text("DELETE FROM import_batch_rows WHERE batch_id = :id"), {"id": batch_id})
        conn.execute(sa.text("DELETE FROM import_batch_sheets WHERE batch_id = :id"), {"id": batch_id})
        conn.execute(sa.text("UPDATE import_batches SET mapped = NULL WHERE id = :id"), {"id": batch_id})

    @staticmethod
    def _sheets(conn: sa.Connection, batch_id: uuid.UUID) -> list[Sheet]:
        """Each sheet's metadata only (`rows` is empty: no cell is stored)."""
        found = conn.execute(
            sa.text("SELECT name, hidden, problem, headings, row_numbers FROM import_batch_sheets WHERE batch_id = :id ORDER BY seq"),
            {"id": batch_id},
        ).all()
        return [Sheet(name=r.name, hidden=r.hidden, problem=r.problem, headings=r.headings, row_numbers=r.row_numbers, rows=[]) for r in found]

    def _sheets_view(self, conn: sa.Connection, actor, batch_id: uuid.UUID, samples: dict[str, list[list[str]]]) -> list[dict]:
        """What the sheet-choice and mapping screens need: headings, counts, the sample (only just after the upload),
        the suggested mapping (the uploader's remembered one for these exact headings, else from the synonyms)."""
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
                    "rows": len(sheet.row_numbers), "sample": samples.get(sheet.name, []), "from_saved": bool(remembered),
                    "suggested": {f.value: i for f, i in mapping.items()},
                }
            )
        return out

    @staticmethod
    def _load(conn: sa.Connection, actor, batch_id: uuid.UUID, write: bool = False, lock: bool = False):
        row = conn.execute(
            sa.text(
                "SELECT id, uploaded_by, file_kind, file_sha256, status, summary, created_at, applied_at, fingerprint, sheet_name, mapping, mapped"
                " FROM import_batches WHERE id = :id"
                + (" FOR UPDATE" if lock else "")
            ),
            {"id": batch_id},
        ).one_or_none()
        if row is None:
            raise NotFound
        if row.uploaded_by != actor.id:
            if not _sees_all(actor):
                raise NotFound
            if write:
                raise NotYours
        return row

    @staticmethod
    def _need_previewed(row) -> None:
        if row.status != PREVIEWED:
            raise NotPreviewed(row.status)
