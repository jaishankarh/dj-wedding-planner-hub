"""The planner (Spec 2.3): normalized rows in, the dry-run preview out.

Pure. Rows are grouped into Households by normalized Household name (sheet order); each Household
becomes `create` or `error` (`update` and `skip` arrive with the matcher). Every error names the
sheet row and field and a fixed code, never the value. A Household with any error is an error as a
whole and is never applied; the rest of the batch still is. Nothing is ever deleted and a blank
cell never overwrites.

    plan(rows, size_cap) -> [one dict per Household]
    summarise(planned)   -> {"households": {"create", "update", "skip", "error"}, "guests": n}
"""

from __future__ import annotations

from datetime import date

from .age_groups import age_group
from .import_normalise import ALLOWED, NormalRow, name_key

ACTIONS = ("create", "update", "skip", "error")
HOUSEHOLD_LEVEL = ("preferred_channel", "preferred_language")  # one value per Household: rows that disagree are an Error


def plan(rows: list[tuple[int, NormalRow]], size_cap: int, edges: dict | None = None, reference: date | None = None) -> list[dict]:
    """`rows` are (sheet row number, normalized row); `edges` and `reference` (the Age Group bands and the
    reference date) give each Guest with a birth date or age their Age Group. Returns one dict per
    Household, in sheet order:
    {"key", "name", "action", "default_side", "preferred_channel", "preferred_language",
     "guests": [{"name", "side", "row", "diet", "food_needs", "access_needs", "birth_date", "stated_age", "age_group"}],
     "contacts": [{"kind", "value", "row", "field", ...postal fields}],
     "errors": [{"row", "field", "code", "allowed"?}], "warnings": [{"row", "field", "code"}]}."""
    groups: dict[str, list[tuple[int, NormalRow]]] = {}
    for number, row in rows:
        groups.setdefault(name_key(row.household_name), []).append((number, row))
    planned = [_household(key, group, size_cap, edges, reference) for key, group in groups.items()]
    _warn_shared_contacts(planned)
    return planned


def _error(row: int, field: str, code: str) -> dict:
    error = {"row": row, "field": field, "code": code}
    if code in ALLOWED:
        error["allowed"] = ALLOWED[code]
    return error


def _household(key: str, group: list[tuple[int, NormalRow]], size_cap: int, edges, reference) -> dict:
    errors = [_error(n, f, c) for n, r in group for f, c in r.errors]
    default_side = next((r.side for _, r in group if r.side), None)
    if default_side is None and not any(e["field"] == "side" for e in errors):
        errors.append(_error(group[0][0], "side", "required"))
    level: dict[str, str | None] = {}
    for name in HOUSEHOLD_LEVEL:
        for number, row in group:
            value = getattr(row, name)
            if value is None:
                continue
            if level.setdefault(name, value) != value:
                errors.append(_error(number, name, "conflicting_value"))
    guests, seen = [], set()
    for number, row in group:
        if not row.guest_name or any(f == "guest_name" for f, _ in row.errors):
            continue
        if name_key(row.guest_name) in seen:
            errors.append(_error(number, "guest_name", "duplicate_guest"))
            continue
        seen.add(name_key(row.guest_name))
        guests.append(_guest(number, row, default_side, edges, reference))
    if len(guests) > size_cap:
        errors.append(_error(group[0][0], "guests", "household_full"))
    errors.sort(key=lambda e: (e["row"], e["field"]))
    return {
        "key": key,
        "name": group[0][1].household_name,
        "action": "error" if errors else "create",
        "default_side": default_side,
        "preferred_channel": level.get("preferred_channel"),
        "preferred_language": level.get("preferred_language") or "en",
        "guests": guests,
        "contacts": _contacts(group),
        "errors": errors,
        "warnings": [],
    }


def _guest(number: int, row: NormalRow, default_side: str | None, edges, reference) -> dict:
    grouped = None
    if edges is not None and (row.birth_date is not None or row.stated_age is not None):
        grouped = age_group(edges, row.birth_date, row.stated_age, reference)
    return {
        "name": row.guest_name, "side": row.side or default_side, "row": number, "diet": row.diet,
        "food_needs": row.food_needs, "access_needs": row.access_needs,
        "birth_date": row.birth_date.isoformat() if row.birth_date else None, "stated_age": row.stated_age, "age_group": grouped,
    }


def _contacts(group: list[tuple[int, NormalRow]]) -> list[dict]:
    """The Household's Contacts in sheet order; the same number, email or address typed twice is one Contact."""
    contacts, taken = [], set()
    for number, row in group:
        found = [("phone", f, v) for f, v in row.phones] + [("email", f, v) for f, v in row.emails]
        for kind, column, value in found:
            if (kind, value) not in taken:
                taken.add((kind, value))
                contacts.append({"kind": kind, "value": value, "row": number, "field": column})
        postal = row.postal
        if postal:
            line = ", ".join(p for p in (" ".join(postal["address_lines"].split()), postal["city"], postal["postal_code"]) if p)
            identity = ("postal", " ".join(postal["address_lines"].split()).casefold(), postal["postal_code"], postal["country"])
            if identity not in taken:
                taken.add(identity)
                contacts.append({"kind": "postal", "value": line, "row": number, "field": "address", **postal})
    return contacts


def _warn_shared_contacts(planned: list[dict]) -> None:
    """A phone or email two Households in the sheet both carry is a warning on each, never an error."""
    owners: dict[tuple[str, str], set[str]] = {}
    for household in planned:
        for contact in household["contacts"]:
            if contact["kind"] != "postal":
                owners.setdefault((contact["kind"], contact["value"]), set()).add(household["key"])
    for household in planned:
        household["warnings"] = [
            {"row": c["row"], "field": c["field"], "code": "shared_contact"}
            for c in household["contacts"]
            if c["kind"] != "postal" and len(owners[(c["kind"], c["value"])]) > 1
        ]


def summarise(planned: list[dict]) -> dict:
    counts = {action: 0 for action in ACTIONS}
    guests = 0
    for household in planned:
        counts[household["action"]] += 1
        if household["action"] != "error":
            guests += len(household["guests"])
    return {"households": counts, "guests": guests}
