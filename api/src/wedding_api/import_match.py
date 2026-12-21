"""The matcher (Spec 2.3): which existing Household, if any, a group of sheet rows is.

A row group matches the existing live Household with the same normalized name (capitals and extra
spaces ignored) that shares at least one Contact with it (same phone or email, or same postal
address). More than one such Household is ambiguous: the planner turns it into an Error naming them.
A same-named Household with no shared Contact is not a match (the group is a new Household).

    match_existing(conn, planned)     -> {name key: {"household": {...}} | {"ambiguous": [{id, name}]}}
    snapshot(conn, keys, lock=False)  -> the fingerprint (SHA-256 hex) of what the preview depended on

The fingerprint covers, for every Household (live or removed) whose normalized name is one of the
sheet's, its row, its Guests' rows and its Contact links' rows, and the Household Size Cap. Apply recomputes it
(locking those Households) and refuses the preview if it differs. Reads only; never writes.
"""

from __future__ import annotations

import hashlib
import json

import sqlalchemy as sa

from . import planning_settings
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


def match_existing(conn: sa.Connection, planned: list[dict]) -> dict[str, dict]:
    wanted = {h["key"]: {contact_identity(c) for c in h["contacts"]} for h in planned}
    live = [r for r in _named(conn, set(wanted)) if r.removed_at is None]
    if not live:
        return {}
    contacts = _live_contacts(conn, [r.id for r in live])
    found: dict[str, list] = {}
    for row in live:
        key = name_key(row.name)
        if {contact_identity(c) for c in contacts.get(row.id, [])} & wanted[key]:
            found.setdefault(key, []).append(row)
    out: dict[str, dict] = {}
    for key, rows in found.items():
        if len(rows) > 1:
            out[key] = {"ambiguous": [{"id": str(r.id), "name": r.name} for r in sorted(rows, key=lambda r: (r.name.casefold(), str(r.id)))]}
        else:
            out[key] = {"household": _load(conn, rows[0], contacts[rows[0].id])}
    return out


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
            "SELECT id, name, side, diet, food_needs, access_needs, birth_date, stated_age FROM guests"
            " WHERE household_id = :id AND removed_at IS NULL ORDER BY lower(name), id"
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
                "stated_age": g.stated_age,
            }
            for g in guests
        ],
    }


def snapshot(conn: sa.Connection, keys: list[str], lock: bool = False) -> str:
    """The fingerprint of what a preview over these name keys depends on (see the module docstring)."""
    named = _named(conn, set(keys))
    ids = [r.id for r in named]
    if lock and ids:
        conn.execute(sa.text("SELECT 1 FROM households WHERE id = ANY(:ids) ORDER BY id FOR UPDATE"), {"ids": ids}).all()
    state = {
        "size_cap": planning_settings.size_cap(conn),
        "households": _rows(conn, "SELECT to_jsonb(t) FROM households t WHERE id = ANY(:ids) ORDER BY id", ids),
        "guests": _rows(conn, "SELECT to_jsonb(t) FROM guests t WHERE household_id = ANY(:ids) ORDER BY id", ids),
        "links": _rows(conn, "SELECT to_jsonb(t) FROM household_contacts t WHERE household_id = ANY(:ids) ORDER BY id", ids),
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _rows(conn: sa.Connection, sql: str, ids: list) -> list:
    return list(conn.execute(sa.text(sql), {"ids": ids}).scalars())
