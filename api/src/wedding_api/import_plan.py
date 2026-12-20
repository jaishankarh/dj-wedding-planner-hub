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

from .import_normalise import NormalRow, name_key

ACTIONS = ("create", "update", "skip", "error")


def plan(rows: list[tuple[int, NormalRow]], size_cap: int) -> list[dict]:
    """`rows` are (sheet row number, normalized row). Returns one dict per Household, in sheet order:
    {"key", "name", "action", "default_side", "guests": [{"name", "side", "row"}],
     "contacts": [{"kind", "value", "row"}], "errors": [{"row", "field", "code"}]}."""
    groups: dict[str, list[tuple[int, NormalRow]]] = {}
    for number, row in rows:
        groups.setdefault(name_key(row.household_name), []).append((number, row))
    return [_household(key, group, size_cap) for key, group in groups.items()]


def _household(key: str, group: list[tuple[int, NormalRow]], size_cap: int) -> dict:
    errors = [{"row": n, "field": f, "code": c} for n, r in group for f, c in r.errors]
    default_side = next((r.side for _, r in group if r.side), None)
    if default_side is None and not any(e["field"] == "side" for e in errors):
        errors.append({"row": group[0][0], "field": "side", "code": "required"})
    guests, seen = [], set()
    for number, row in group:
        if not row.guest_name or any(f == "guest_name" for f, _ in row.errors):
            continue
        if name_key(row.guest_name) in seen:
            errors.append({"row": number, "field": "guest_name", "code": "duplicate_guest"})
            continue
        seen.add(name_key(row.guest_name))
        guests.append({"name": row.guest_name, "side": row.side or default_side, "row": number})
    if len(guests) > size_cap:
        errors.append({"row": group[0][0], "field": "guests", "code": "household_full"})
    contacts, taken = [], set()
    for number, row in group:
        for kind in ("phone", "email"):
            value = getattr(row, kind)
            if value and (kind, value) not in taken:  # the same number typed twice is one Contact
                taken.add((kind, value))
                contacts.append({"kind": kind, "value": value, "row": number})
    errors.sort(key=lambda e: (e["row"], e["field"]))
    return {
        "key": key,
        "name": group[0][1].household_name,
        "action": "error" if errors else "create",
        "default_side": default_side,
        "guests": guests,
        "contacts": contacts,
        "errors": errors,
    }


def summarise(planned: list[dict]) -> dict:
    counts = {action: 0 for action in ACTIONS}
    guests = 0
    for household in planned:
        counts[household["action"]] += 1
        if household["action"] != "error":
            guests += len(household["guests"])
    return {"households": counts, "guests": guests}
