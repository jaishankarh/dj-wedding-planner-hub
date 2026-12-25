"""The Headcount module (Spec 6c.1; ADR-018, ADR-023): Headcount Items and their Proposed Headcount.

    items(conn, ceremony_id)                          a Ceremony's Items, oldest first
    add_item(conn, ceremony_id, body, by, now)        {name, kind, include_infants?}
    edit_item(conn, item_id, body)                    {name?, include_infants?}; the Kind never changes
    remove_item(conn, item_id, by, now)               marked removed, never deleted
    proposal(conn, item_id, today)                    the Proposed Headcount of one Item

    invitees(conn, ceremony_id, today)                who is counted: one `Invitee` per invited Guest
    tally(invitees, kind, include_infants)            the counting rules, a pure function over them

The counting rules (`today` only dates Age Groups while no Ceremony is dated):
- who: the Invitation resolver's Guests (so not Excluded, removed, or of a Household that is removed or
  not accepted: Proposed and erased Households never count);
- **Confirmed** is attending; **Maximum** is everyone invited who hasn't answered Not attending;
- a Diet not answered counts as Veg; a Guest counts under each of their Food Needs;
- Meals count plates: Adults and Teens an adult plate, Children a child plate, Infants none (they are
  left out of every number and split, and shown as `plates.infant`);
- the other Kinds count people, leaving Infants out unless the Item includes them;
- **Expected** is null until the rules baseline, and `explanation` and `ai` with it.

Health Notes are never read here (ADR-023): this module doesn't import `health_notes`, and Spec 2.4's
exposure guard walks its routes.

Errors are `HeadcountError(code, status)`; an unknown or removed Item or Ceremony is `not_found`.
Nothing here logs: the routes log ids and counts only (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

import sqlalchemy as sa

from . import ceremonies, planning_settings
from .age_groups import age_group, first_ceremony_date
from .households import DIETS, FOOD_NEEDS
from .invitations import invited_guests
from .rsvp import answers_for

KINDS = ("meals", "seats", "return_gifts", "other")
NAME_MAX = 80
SIDES = ("bride", "groom")
EDITABLE = ("name", "include_infants")


class HeadcountError(Exception):
    def __init__(self, code: str, status: int = 422, fields: dict[str, str] | None = None):
        super().__init__(code)
        self.code, self.status, self.fields = code, status, fields


def _not_found() -> HeadcountError:
    return HeadcountError("not_found", 404)


_COLUMNS = "id, ceremony_id, kind, name, include_infants"


def _shape(row) -> dict:
    return {
        "id": str(row.id), "ceremony_id": str(row.ceremony_id), "name": row.name, "kind": row.kind,
        "include_infants": row.include_infants,
    }


def _ceremony(conn: sa.Connection, ceremony_id) -> None:
    if ceremony_id is None or ceremonies.ceremony(conn, ceremony_id) is None:
        raise _not_found()


def items(conn: sa.Connection, ceremony_id) -> list[dict]:
    _ceremony(conn, ceremony_id)
    rows = conn.execute(
        sa.text(
            f"SELECT {_COLUMNS} FROM headcount_items WHERE ceremony_id = :c AND removed_at IS NULL ORDER BY created_at, name, id"
        ),
        {"c": ceremony_id},
    )
    return [_shape(r) for r in rows]


def add_item(conn: sa.Connection, ceremony_id, body, by: uuid.UUID, now: datetime) -> dict:
    _ceremony(conn, ceremony_id)
    body = body if isinstance(body, dict) else {}
    values = {"name": body.get("name"), "kind": body.get("kind"), "include_infants": body.get("include_infants", False)}
    row = conn.execute(
        sa.text(
            "INSERT INTO headcount_items (id, ceremony_id, kind, name, include_infants, created_by, created_at)"
            f" VALUES (:id, :c, :kind, :name, :include_infants, :by, :at) RETURNING {_COLUMNS}"
        ),
        {"id": uuid.uuid4(), "c": ceremony_id, "by": by, "at": now, **_checked(values, values["kind"])},
    ).one()
    return _shape(row)


def edit_item(conn: sa.Connection, item_id, body) -> dict:
    """Rename it, or change whether it includes Infants. Any other field (the Kind) is refused."""
    row = _item(conn, item_id, lock=True)
    body = body if isinstance(body, dict) else {}
    unknown = {key: "not_editable" for key in body if key not in EDITABLE}
    if unknown or not body:
        raise HeadcountError("invalid_request", 422, unknown or None)
    values = _checked(body, row.kind)
    sets = ", ".join(f"{key} = :{key}" for key in values)
    changed = conn.execute(
        sa.text(f"UPDATE headcount_items SET {sets} WHERE id = :id RETURNING {_COLUMNS}"), {**values, "id": row.id}
    ).one()
    return _shape(changed)


def remove_item(conn: sa.Connection, item_id, by: uuid.UUID, now: datetime) -> dict:
    row = _item(conn, item_id, lock=True)
    conn.execute(
        sa.text("UPDATE headcount_items SET removed_at = :at, removed_by = :by WHERE id = :id"),
        {"at": now, "by": by, "id": row.id},
    )
    return _shape(row)


def _checked(values: dict, kind) -> dict:
    """`values` cleaned, or `invalid_request` naming each wrong field (never echoing the value)."""
    fields: dict[str, str] = {}
    if "kind" in values and values["kind"] not in KINDS:
        fields["kind"] = "unknown"
    if "name" in values:
        name = values["name"].strip() if isinstance(values["name"], str) else ""
        if not 1 <= len(name) <= NAME_MAX:
            fields["name"] = "invalid"
        values = {**values, "name": name}
    if "include_infants" in values:
        if not isinstance(values["include_infants"], bool):
            fields["include_infants"] = "invalid"
        elif values["include_infants"] and kind == "meals":
            fields["include_infants"] = "not_for_meals"
    if fields:
        raise HeadcountError("invalid_request", 422, fields)
    return values


# ---- counting ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Invitee:
    """One Guest invited to the Ceremony, with only what counting needs: no name and no Contact."""

    guest_id: uuid.UUID
    household_id: uuid.UUID
    side: str
    diet: str  # "veg" | "non_veg" | "jain": not answered is already Veg
    food_needs: tuple[str, ...]
    age_group: str  # "infant" | "child" | "teen" | "adult"
    answer: str | None  # "attending" | "not_attending" | None (not yet answered)


def invitees(conn: sa.Connection, ceremony_id, today: date) -> list[Invitee]:
    invited, params = invited_guests(ceremony_id)
    answered, more = answers_for(ceremony_id)
    rows = conn.execute(
        sa.text(
            "SELECT g.id, g.household_id, g.side, g.diet, g.food_needs, g.birth_date, g.stated_age, a.answer"
            f" FROM ({invited}) i JOIN guests g ON g.id = i.guest_id LEFT JOIN ({answered}) a ON a.guest_id = g.id"
        ),
        {**params, **more},
    ).all()
    edges, reference = planning_settings.bands(conn), first_ceremony_date(conn, today)
    return [
        Invitee(
            r.id, r.household_id, r.side, r.diet or "veg", tuple(r.food_needs),
            age_group(edges, r.birth_date, r.stated_age, reference), r.answer,
        )
        for r in rows
    ]


def tally(guests: Iterable[Invitee], kind: str, include_infants: bool) -> dict:
    """`{confirmed, expected, maximum, by_diet, by_food_need, by_side, plates}`; each split's and each
    plate's value is `{confirmed, expected, maximum}`. `plates` is None for Kinds other than Meals."""
    invited = [g for g in guests if g.answer != "not_attending"]  # the ceiling
    with_infants = include_infants and kind != "meals"
    counted = [g for g in invited if with_infants or g.age_group != "infant"]

    def measures(members: list[Invitee]) -> dict:
        return {"confirmed": sum(g.answer == "attending" for g in members), "expected": None, "maximum": len(members)}

    total = measures(counted)
    plates = None
    if kind == "meals":
        plates = {
            "adult": measures([g for g in counted if g.age_group in ("adult", "teen")]),
            "child": measures([g for g in counted if g.age_group == "child"]),
            "infant": measures([g for g in invited if g.age_group == "infant"]),
        }
    return {
        **total,
        "by_diet": {diet: measures([g for g in counted if g.diet == diet]) for diet in DIETS},
        "by_food_need": {need: measures([g for g in counted if need in g.food_needs]) for need in FOOD_NEEDS},
        "by_side": {side: measures([g for g in counted if g.side == side]) for side in SIDES},
        "plates": plates,
    }


def _item(conn: sa.Connection, item_id, lock: bool = False):
    """The live Item's row, of a Ceremony still listed; else `not_found`."""
    if item_id is None:
        raise _not_found()
    row = conn.execute(
        sa.text(
            f"SELECT {_COLUMNS} FROM headcount_items WHERE id = :id AND removed_at IS NULL"
            + (" FOR UPDATE" if lock else "")
        ),
        {"id": item_id},
    ).one_or_none()
    if row is None:
        raise _not_found()
    _ceremony(conn, row.ceremony_id)
    return row


def proposal(conn: sa.Connection, item_id, today: date) -> dict:
    row = _item(conn, item_id)
    numbers = tally(invitees(conn, row.ceremony_id, today), row.kind, row.include_infants)
    return {"item": _shape(row), **numbers, "explanation": None, "ai": None}
