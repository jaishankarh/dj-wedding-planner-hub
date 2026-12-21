"""The matcher (Spec 2.3): which existing Household, if any, a group of sheet rows is.

A row group matches the existing live Household with the same normalized name (capitals and extra
spaces ignored) that shares at least one Contact with it (same phone or email, or same postal
address). More than one such Household is ambiguous: the planner turns it into an Error naming them.
A same-named Household with no shared Contact is not a match (the group is a new Household).
Only Households in the uploader's Manage Households reach (Spec 2.2's one access check, `Reach`) are
matched, named or warned about: one outside it (a Proposed Household, another Inviter's Circle) is as
if it didn't exist, so an import can't change or reveal it.

    match_existing(conn, planned, reach) -> {name key: {"household": {...}} | {"ambiguous": [{id, name}]} | {"same_name": True}}
    snapshot(conn, planned, lock=False)  -> the fingerprint (SHA-256 hex) of what the preview depended on

`same_name` is a live Household with the group's name that shares no Contact with it (not a match; the
planner warns that the group is probably a duplicate).

The fingerprint covers every Household (live or removed) whose normalized name is one of the sheet's, and
every Household that shares a phone or email with a row group: its row, its Guests' rows and its Contact
links' rows; the Contacts' own rows (their values drive matching and shared-Contact warnings); and the
Household Size Cap. Apply recomputes it (locking those Households) and refuses the preview if it differs.
Reads only; never writes.
"""

from __future__ import annotations

import hashlib
import json

import sqlalchemy as sa

from . import planning_settings
from .access import Reach
from .import_normalise import name_key


def contact_identity(contact: dict) -> tuple:
    """What makes two Contacts the same: a phone or email by value, a postal address by its lines, code and country."""
    if contact["kind"] == "postal":
        return ("postal", " ".join((contact.get("address_lines") or "").split()).casefold(), contact.get("postal_code"), contact.get("country"))
    return (contact["kind"], contact["value"])


def _named(conn: sa.Connection, keys: set[str]) -> list:
    """Every Household (live or removed, for the fingerprint) whose normalized name is one of `keys`."""
    rows = conn.execute(sa.text("SELECT id, name, updated_at, removed_at FROM households ORDER BY id")).all()
    return [r for r in rows if name_key(r.name) in keys]


def match_existing(conn: sa.Connection, planned: list[dict], reach: Reach) -> dict[str, dict]:
    wanted = {h["key"]: {contact_identity(c) for c in h["contacts"]} for h in planned}
    live = _within(conn, [r for r in _named(conn, set(wanted)) if r.removed_at is None], reach)
    if not live:
        return {}
    contacts = _live_contacts(conn, [r.id for r in live])
    found: dict[str, list] = {}
    for row in live:
        key = name_key(row.name)
        if {contact_identity(c) for c in contacts.get(row.id, [])} & wanted[key]:
            found.setdefault(key, []).append(row)
    out: dict[str, dict] = {key: {"same_name": True} for key in {name_key(r.name) for r in live} - set(found)}
    for key, rows in found.items():
        if len(rows) > 1:
            out[key] = {"ambiguous": [{"id": str(r.id), "name": r.name} for r in sorted(rows, key=lambda r: (r.name.casefold(), str(r.id)))]}
        else:
            out[key] = {"household": _load(conn, rows[0], contacts[rows[0].id])}
    return out


def _within(conn: sa.Connection, rows: list, reach: Reach) -> list:
    """`rows` cut down to the Households in `reach` (its SQL clause, joined as the module's rule asks)."""
    if not rows:
        return []
    clause, params = reach.clause("h")
    inside = {
        r.id for r in conn.execute(sa.text(f"SELECT h.id FROM households h WHERE h.id = ANY(:ids) AND {clause}"), {"ids": [r.id for r in rows], **params})
    }
    return [r for r in rows if r.id in inside]


def _live_contacts(conn: sa.Connection, ids: list) -> dict:
    out: dict = {}
    for r in conn.execute(
        sa.text(
            "SELECT hc.household_id, c.kind, c.value, c.address_lines, c.city, c.postal_code, c.country"
            " FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
            " WHERE hc.household_id = ANY(:ids) AND hc.removed_at IS NULL"
        ),
        {"ids": ids},
    ):
        out.setdefault(r.household_id, []).append(
            {"kind": r.kind, "value": r.value, "address_lines": r.address_lines, "city": r.city, "postal_code": r.postal_code, "country": r.country}
        )
    return out


def _load(conn: sa.Connection, row, contacts: list[dict]) -> dict:
    """The existing Household as the planner compares it: its fields, live Guests and Contacts."""
    fields = conn.execute(
        sa.text("SELECT default_side, preferred_language, preferred_channel FROM households WHERE id = :id"), {"id": row.id}
    ).one()
    guests = conn.execute(
        sa.text(
            "SELECT id, name, side, diet, food_needs, access_needs, birth_date, stated_age,"
            " EXISTS (SELECT 1 FROM household_contacts hc WHERE hc.owner_guest_id = guests.id AND hc.removed_at IS NULL) AS owns_contact"
            " FROM guests WHERE household_id = :id AND removed_at IS NULL ORDER BY lower(name), id"
        ),
        {"id": row.id},
    ).all()
    return {
        "id": str(row.id), "name": row.name, "default_side": fields.default_side,
        "preferred_language": fields.preferred_language, "preferred_channel": fields.preferred_channel,
        "contacts": contacts,
        "guests": [
            {
                "id": str(g.id), "name": g.name, "side": g.side, "diet": g.diet, "food_needs": list(g.food_needs),
                "access_needs": list(g.access_needs), "birth_date": g.birth_date.isoformat() if g.birth_date else None,
                "stated_age": g.stated_age, "owns_contact": g.owns_contact,
            }
            for g in guests
        ],
    }


def snapshot(conn: sa.Connection, planned: list[dict], lock: bool = False) -> str:
    """The fingerprint of what a preview over these planned Households depends on (see the module docstring)."""
    named = _named(conn, {h["key"] for h in planned})
    wanted = sorted({(c["kind"], c["value"]) for h in planned for c in h["contacts"] if c["kind"] != "postal"})
    by_value = {"kinds": [k for k, _ in wanted], "values": [v for _, v in wanted]}
    sharing = conn.execute(
        sa.text(
            "SELECT DISTINCT hc.household_id FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
            " WHERE (c.kind, c.value) IN (SELECT * FROM unnest(CAST(:kinds AS text[]), CAST(:values AS text[])))"
        ),
        by_value,
    ).scalars().all()
    ids = sorted({r.id for r in named} | set(sharing))
    if lock and ids:
        conn.execute(sa.text("SELECT 1 FROM households WHERE id = ANY(:ids) ORDER BY id FOR UPDATE"), {"ids": ids}).all()
    state = {
        "size_cap": planning_settings.size_cap(conn),
        "households": _rows(conn, "SELECT to_jsonb(t) FROM households t WHERE id = ANY(:ids) ORDER BY id", ids),
        "guests": _rows(conn, "SELECT to_jsonb(t) FROM guests t WHERE household_id = ANY(:ids) ORDER BY id", ids),
        "links": _rows(conn, "SELECT to_jsonb(t) FROM household_contacts t WHERE household_id = ANY(:ids) ORDER BY id", ids),
        "contacts": _rows(
            conn,
            "SELECT to_jsonb(c) FROM contacts c WHERE c.id IN (SELECT contact_id FROM household_contacts WHERE household_id = ANY(:ids)) ORDER BY c.id",
            ids,
        ),
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _rows(conn: sa.Connection, sql: str, ids: list) -> list:
    return list(conn.execute(sa.text(sql), {"ids": ids}).scalars())
