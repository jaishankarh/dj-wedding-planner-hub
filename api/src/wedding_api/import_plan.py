"""The planner (Spec 2.3): normalized rows in, the dry-run preview out.

Pure. Rows are grouped into Households by normalized Household name (sheet order); each Household
becomes `create` or `error`. Then `reconcile` takes the matcher's answer (`import_match`): a Household
that is an existing one becomes `update` (with field-level old -> new `changes`) or `skip` (nothing
changes), and one that matches several becomes an `error` naming them. Last, `decide` (#146) settles what
each Household costs its proposer and whether the uploader may accept it. Every error names the sheet row
and field and a fixed code, never the value. A Household with any error is an error as a whole and is
never applied; the rest of the batch still is. Nothing is ever deleted and a blank cell never
overwrites.

    plan(rows, size_cap)                        -> [one dict per Household]
    name_proposers(planned, proposers)          -> the same list; each proposer named, or an error
    reconcile(planned, matches, size_cap, ...)  -> the same list, matched Households now update, skip or error
    decide(planned, proposers, size_cap, uploader) -> the same list; merges, Acceptance and Quotas, in sheet order
    summarise(planned)                          -> {"households": {...}, "guests": n, "guest_actions": {...}}

A matched Household carries `match` ({id, name}) and `changes`:
    {"household": {field: [old, new]},          # default_side, preferred_channel, preferred_language
     "contacts": [new Contacts, as in `contacts`],
     "guests": [{"action": "create" | "update", "id"?, "name", "row", "changes": {field: [old, new]}}]}

`route` says how Apply writes a Household: "new" (propose it), "merge" (add the proposer to the Proposed
Household `targets[0]`), "proposal" (edit the proposer's own waiting proposal) or "household" (an accepted
one). `accepts` is True when Apply also accepts it. `PRIVATE` keys never leave the API.
"""

from __future__ import annotations

from datetime import date

from .age_groups import age_group
from .import_match import contact_identity
from .import_normalise import ALLOWED, NormalRow, name_key

ACTIONS = ("create", "update", "skip", "error")
PRIVATE = ("key", "route", "targets", "taken_names")  # for Apply and the planner; never in a response
HOUSEHOLD_LEVEL = ("preferred_channel", "preferred_language", "proposer", "status")  # one value per Household: rows that disagree are an Error


def plan(rows: list[tuple[int, NormalRow]], size_cap: int, edges: dict | None = None, reference: date | None = None) -> list[dict]:
    """`rows` are (sheet row number, normalized row); `edges` and `reference` (the Age Group bands and the
    reference date) give each Guest with a birth date or age their Age Group. Returns one dict per
    Household, in sheet order:
    {"key", "name", "action", "default_side", "preferred_channel", "preferred_language",
     "proposer": {"email", "row", "id", "name"} | None, "status": "proposed" | "accepted", "accepts": bool,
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
    if "proposer" not in level and not any(e["field"] == "proposer" for e in errors):
        errors.append(_error(group[0][0], "proposer", "required"))
    given_on = {name: next((n for n, row in group if getattr(row, name)), group[0][0]) for name in ("proposer", "status")}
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
        "row": group[0][0],
        "name": group[0][1].household_name,
        "action": "error" if errors else "create",
        "default_side": default_side,
        "preferred_channel": level.get("preferred_channel"),
        "preferred_language": level.get("preferred_language") or "en",
        "language_given": level.get("preferred_language"),
        "proposer": {"email": level["proposer"], "row": given_on["proposer"], "id": None, "name": None} if "proposer" in level else None,
        "status": level.get("status") or "proposed",
        "status_row": given_on["status"],
        "accepts": False,
        "route": "new",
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
        "name": row.guest_name, "side": row.side or default_side, "side_given": row.side, "row": number, "diet": row.diet,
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


def name_proposers(planned: list[dict], proposers: dict[str, dict]) -> list[dict]:
    """Put a name to each Household's proposer (`import_proposers.resolve`'s answer), or an error: nobody's staff
    email, a deactivated person, or someone who may not propose Households."""
    for household in planned:
        given = household["proposer"]
        if given is None:
            continue
        found = proposers.get(given["email"])
        code = (
            "unknown_proposer" if found is None
            else "inactive_proposer" if not found["active"]
            else "cannot_propose" if not found["may_propose"]
            else None
        )
        if code:
            _refuse(household, _error(given["row"], "proposer", code))
        else:
            given.update(id=found["id"], name=found["name"])
    return planned


def _refuse(household: dict, error: dict) -> None:
    household["errors"].append(error)
    household["errors"].sort(key=lambda e: (e["row"], e["field"]))
    household["action"] = "error"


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
    actions = {"create": 0, "update": 0, "skip": 0}
    for household in planned:
        counts[household["action"]] += 1
        if household["action"] == "error":
            continue
        guests += len(household["guests"])
        if household["action"] == "create":
            actions["create"] += len(household["guests"])
            continue
        made = sum(1 for g in household["changes"]["guests"] if g["action"] == "create")
        updated = sum(1 for g in household["changes"]["guests"] if g["action"] == "update")
        actions["create"] += made
        actions["update"] += updated
        actions["skip"] += len(household["guests"]) - made - updated
    return {"households": counts, "guests": guests, "guest_actions": actions}


# --- re-upload: matched Households (Update / Skip) ---------------------------------------------------

GUEST_FIELDS = ("side", "diet", "food_needs", "access_needs", "birth_date", "stated_age")
CONTACT_FIELDS = ("phone", "phone_2", "phone_3", "email", "email_2", "address", "city", "postal_code", "country")
MINOR_DETAILS = ("diet", "food_needs", "access_needs", "birth_date", "stated_age")  # a minor's need Enter RSVPs (Spec 2.1)
SKIPPED_ERRORS = (("guests", "household_full"), ("side", "required"))  # judged again against the existing Household


def reconcile(
    planned: list[dict], matches: dict[str, dict], size_cap: int, edges: dict | None = None,
    reference: date | None = None, may_enter_rsvps: bool = True,
) -> list[dict]:
    """Turn each Household the matcher found into `update`, `skip` or `error` (in place; returns `planned`)."""
    for household in planned:
        found = matches.get(household["key"])
        if found is None:
            continue
        if "ambiguous" in found:
            _refuse(household, {"row": household["row"], "field": "household", "code": "ambiguous_match", "matches": found["ambiguous"]})
        elif "household" in found:
            household["route"] = "household"
            _match(household, found["household"], size_cap, edges, reference, may_enter_rsvps)
        elif "own" in found:
            household["route"] = "proposal"
            if found["own"].get("locked"):
                _leave_alone(household)
            else:
                _match(household, found["own"], size_cap, edges, reference, may_enter_rsvps)
        elif "already_proposed" in found:
            _refuse(household, {"row": household["row"], "field": "household", "code": "already_proposed", "matches": [{"name": found["already_proposed"]}]})
        elif "merge" in found:
            _merge(household, found["merge"])
        elif household["action"] == "create":
            if found.get("same_name"):
                household["warnings"].append({"row": household["row"], "field": "household_name", "code": "same_name_exists"})
            for contact in household["contacts"]:
                names = found.get("shares", {}).get((contact["kind"], contact["value"]))
                if names:
                    household["warnings"].append({"row": contact["row"], "field": contact["field"], "code": "shared_with_accepted", "households": names})
    return planned


def _leave_alone(household: dict) -> None:
    """The proposer's waiting proposal, in a queue the uploader doesn't accept for: they couldn't edit it in the app, so
    the import neither changes it nor says what differs."""
    household["changes"] = {"household": {}, "contacts": [], "guests": []}
    household["warnings"].append({"row": household["row"], "field": "household", "code": "proposal_not_yours"})
    household["errors"] = [e for e in household["errors"] if (e["field"], e["code"]) not in SKIPPED_ERRORS]
    household["action"] = "error" if household["errors"] else "skip"


def _merge(household: dict, into: dict) -> None:
    """Add the proposer to a Proposed Household other people proposed (Spec 2.2's merge rule): new Contacts and Guests
    join it, nothing already there changes. A proposal the uploader couldn't open in the app (`seen` is False) is not
    described: everything the sheet brings is listed, present there or not. What `decide` still needs is kept in
    `taken_names` until then."""
    there, inside = (into["contacts"], into["guests"]) if into["seen"] else (set(), set())
    household["route"] = "merge"
    household["targets"] = into["ids"]
    household["merge"] = {"name": into["name"], "proposers": into["proposers"], "several": len(into["ids"]) > 1}
    household["taken_names"] = sorted(into["guests"])
    household["changes"] = {
        "household": {},
        "contacts": [c for c in household["contacts"] if (c["kind"], c["value"]) not in there],
        "guests": [_new_guest(g, g["side"]) for g in household["guests"] if name_key(g["name"]) not in inside],
    }
    if not household["errors"]:
        household["action"] = "update"


def _new_guest(guest: dict, side: str | None) -> dict:
    values = {"name": guest["name"], "side": side, **{k: guest[k] for k in ("diet", "food_needs", "access_needs", "birth_date", "stated_age")}}
    return {"action": "create", "name": guest["name"], "row": guest["row"], "changes": {k: [None, v] for k, v in values.items() if v not in (None, [])}}


def decide(planned: list[dict], proposers: dict[str, dict], size_cap: int, uploader: str) -> list[dict]:
    """The rules of Propose -> Accept, one Household at a time in sheet order (in place; returns `planned`):

    - an accepted Household is only updated: its status and Proposer columns change nothing;
    - `accepted` needs an uploader who may accept for the proposer; a Proposed Household needs a Contact;
    - rows merging into one Proposed Household share its Size Cap, and it can be accepted for only one of them;
    - a proposer joins a Proposed Household once: a second group of theirs that would merge into it is an Error;
    - each new or merged Household takes one place of its proposer's Invitation Quota; one in error takes none. The
      numbers are given only to an uploader who sees that person's usage in the app (their acceptor, or themself).
    """
    placed: dict[str, int] = {}
    seats: dict[str, set[str]] = {}
    accepted: set[str] = set()
    joined: dict[tuple[str, str], str] = {}  # (proposer, Household) -> the sheet's name for it
    for household in planned:  # Guests that updates of a waiting proposal add are written before any merge into it
        if household["route"] == "proposal" and household["action"] == "update":
            seats[household["targets"][0]] = {name_key(n) for n in household["taken_names"]}
    for household in planned:
        inside = household.pop("taken_names", None)
        if household["route"] == "household" or household["proposer"] is None or household["proposer"]["id"] is None:
            continue
        person = proposers[household["proposer"]["email"]]
        target = household.get("targets", [None])[0]
        if household["status"] == "accepted":
            if not person["may_accept"]:
                _refuse(household, _error(household["status_row"], "status", "cannot_accept_for_proposer"))
            elif target in accepted:
                _refuse(household, _error(household["status_row"], "status", "accepted_for_another"))
        elif household["route"] == "new" and not household["contacts"] and not any(e["field"] in CONTACT_FIELDS for e in household["errors"]):
            _refuse(household, _error(household["row"], "contacts", "required"))
        joins = [(person["id"], t) for t in household["targets"]] if household["route"] == "merge" else []
        twice = next((joined[j] for j in joins if j in joined), None)
        if twice:
            _refuse(household, {**_error(household["row"], "household", "already_proposed"), "matches": [{"name": twice}]})
        if household["route"] == "merge" and household["action"] != "error":
            taken = seats.setdefault(target, set(inside))
            joining = taken | {name_key(g["name"]) for g in household["guests"]}
            if len(joining) > max(size_cap, len(taken)):
                _refuse(household, _error(household["row"], "guests", "household_full"))
        if household["action"] == "error":
            continue
        email, accepts = household["proposer"]["email"], household["status"] == "accepted"
        adding = 1 if household["route"] in ("new", "merge") else 0
        used = person["used"] + placed.get(email, 0)
        if (adding or accepts) and used + adding > person["quota"]:
            numbers = {"quota": person["quota"], "used": used} if person["may_accept"] or person["id"] == uploader else {}
            _refuse(household, {**_error(household["proposer"]["row"], "proposer", "over_quota"), **numbers})
            continue
        placed[email] = placed.get(email, 0) + adding
        household["accepts"] = accepts
        if household["route"] == "merge":
            seats[target] = joining
            joined[person["id"], target] = household["name"]
        if accepts:
            accepted.add(target or household["key"])
            household["action"] = "update" if household["action"] == "skip" else household["action"]
    return planned


def _match(household: dict, existing: dict, size_cap: int, edges, reference, may_enter_rsvps: bool) -> None:
    household["errors"] = [e for e in household["errors"] if (e["field"], e["code"]) not in SKIPPED_ERRORS]
    household["match"] = {"id": existing["id"], "name": existing["name"]}
    household["targets"] = [existing["id"]]
    others = existing.get("others", set())  # Guests another proposer added to a merged proposal: there, and not this row's to change
    changes = {"household": {} if existing.get("merged") else _household_changes(household, existing), "contacts": [], "guests": []}
    known = {contact_identity(c) for c in existing["contacts"]}
    changes["contacts"] = [c for c in household["contacts"] if contact_identity(c) not in known]
    by_name: dict[str, list[dict]] = {}
    for guest in existing["guests"]:
        by_name.setdefault(name_key(guest["name"]), []).append(guest)
    creating = 0
    for guest in household["guests"]:
        if name_key(guest["name"]) in others:
            continue
        found = by_name.get(name_key(guest["name"]), [])
        if len(found) > 1:
            household["errors"].append(_error(guest["row"], "guest_name", "ambiguous_guest"))
        elif found:
            diff = _guest_changes(guest, found[0])
            if diff:
                household["errors"].extend(_needs_rsvps(guest, found[0], diff, edges, reference, may_enter_rsvps))
                household["errors"].extend(_minor_owner(guest, found[0], diff, edges, reference))
                changes["guests"].append({"action": "update", "id": found[0]["id"], "name": found[0]["name"], "row": guest["row"], "changes": diff})
        else:
            creating += 1
            side = guest["side_given"] or household["default_side"] or existing["default_side"]
            changes["guests"].append(_new_guest(guest, side))
    if creating and len(existing["guests"]) + len(others) + creating > size_cap:
        household["errors"].append(_error(household["row"], "guests", "household_full"))
    household["errors"].sort(key=lambda e: (e["row"], e["field"]))
    household["changes"] = changes
    household["taken_names"] = sorted({*by_name, *others, *(name_key(g["name"]) for g in household["guests"])})
    changed = changes["household"] or changes["contacts"] or changes["guests"]
    household["action"] = "error" if household["errors"] else ("update" if changed else "skip")


def _household_changes(household: dict, existing: dict) -> dict:
    given = {
        "default_side": household["default_side"],
        "preferred_channel": household["preferred_channel"],
        "preferred_language": household["language_given"],
    }
    return {k: [existing[k], v] for k, v in given.items() if v is not None and v != existing[k]}


def _guest_changes(guest: dict, existing: dict) -> dict:
    """Field-level old -> new for one matched Guest. Blank cells never erase; an age never replaces a birth date."""
    out: dict[str, list] = {}
    for field in ("side", "diet"):
        new = guest["side_given"] if field == "side" else guest[field]
        if new is not None and new != existing[field]:
            out[field] = [existing[field], new]
    for field in ("food_needs", "access_needs"):
        if guest[field] and sorted(guest[field]) != sorted(existing[field]):
            out[field] = [existing[field], sorted(guest[field])]
    if guest["birth_date"] is not None:
        if guest["birth_date"] != existing["birth_date"]:
            out["birth_date"] = [existing["birth_date"], guest["birth_date"]]
            if existing["stated_age"] is not None:
                out["stated_age"] = [existing["stated_age"], None]
    elif guest["stated_age"] is not None and existing["birth_date"] is None and guest["stated_age"] != existing["stated_age"]:
        out["stated_age"] = [existing["stated_age"], guest["stated_age"]]
    return out


def _needs_rsvps(guest: dict, existing: dict, diff: dict, edges, reference, may_enter_rsvps: bool) -> list[dict]:
    """Spec 2.1: a minor's details (and anyone's age) change only with Enter RSVPs; same rule as editing the Guest."""
    if may_enter_rsvps or edges is None:
        return []
    birth = date.fromisoformat(existing["birth_date"]) if existing["birth_date"] else None
    was = age_group(edges, birth, existing["stated_age"], reference, existing["minor_age_erased"])
    if was != "adult" and any(k in MINOR_DETAILS for k in diff):
        return [_error(guest["row"], next(k for k in MINOR_DETAILS if k in diff), "needs_enter_rsvps")]
    return []


def _minor_owner(guest: dict, existing: dict, diff: dict, edges, reference) -> list[dict]:
    """Spec 2.1: a minor never owns a Contact. A re-upload that would make an owning Guest a minor is a row
    Error here, so Apply never has to refuse the whole batch (same code as editing the Guest in the app)."""
    if edges is None or not existing.get("owns_contact") or not ("birth_date" in diff or "stated_age" in diff):
        return []
    birth = date.fromisoformat(diff["birth_date"][1]) if "birth_date" in diff else (date.fromisoformat(existing["birth_date"]) if existing["birth_date"] else None)
    age = diff["stated_age"][1] if "stated_age" in diff else existing["stated_age"]
    if age_group(edges, birth, age, reference) == "adult":
        return []
    return [_error(guest["row"], "birth_date" if "birth_date" in diff else "age", "minor_cannot_own_contact")]
