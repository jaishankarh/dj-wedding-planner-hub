"""The matcher (Spec 2.3): which existing Household, if any, a group of sheet rows is.

A row group matches the existing accepted Household with the same normalized name (capitals and extra
spaces ignored) that shares at least one Contact with it (same phone or email, or same postal
address). More than one such Household is ambiguous: the planner turns it into an Error naming them.
A same-named Household with no shared Contact is not a match (the group is a new Household).
Only accepted Households in the uploader's Manage Households reach (Spec 2.2's one access check, `Reach`)
are matched, named or warned about: one outside it is as if it didn't exist, so an import can't change or
reveal it.

A group that is no accepted Household is then compared with the **Proposed** ones (#146), by phone or email
only, as proposing one by one does (Spec 2.2's merge rule). In this order:

1. the group's proposer already proposed a Household of this name, and any Contact is shared (a postal address
   too, as for accepted ones): it is that proposal (`own`);
2. the proposer was merged or joined into a Household under another name, and it has a Guest of the group:
   it is that Household, Proposed (`own`) or accepted (`household`), so a merged row re-uploads as itself;
3. the proposer already proposed one under another name: `already_proposed` (Spec 2.2 refuses that), unless
   the sheet names that Household in a group of its own, in which case the two are kept apart;
4. it shares a Contact with other proposers' Households: `merge` into the oldest.

    match_existing(conn, planned, reach, accept, uploader) -> {name key: answer}, an answer holding any of
        "household": {...}                 the accepted Household it is
        "ambiguous": [{id, name}]          several it could be
        "same_name": True                  a live accepted Household has the name but shares no Contact (a likely duplicate)
        "shares": {(kind, value): [name]}  accepted Households of another name with that phone or email
        "own": {...}                       the proposer's own waiting proposal; `locked` when the uploader couldn't edit it
        "already_proposed": name
        "merge": {"ids", "name", "proposers", "guests", "contacts", "seen"}   `seen`: the uploader could open it
    snapshot(conn, planned, proposers, lock=False)  -> the fingerprint (SHA-256 hex) of what the preview depended on

The names a `merge` carries (the Household, its proposers) are what Spec 2.2's live duplicate warning tells
anyone who types that phone number; `guests` and `contacts` are for the planner alone.

The fingerprint covers every Household (live or removed) whose normalized name is one of the sheet's, and
every Household that shares a phone or email with a row group: its row, its Guests' rows, its proposals and its
Contact links' rows; the Contacts' own rows (their values drive matching and shared-Contact warnings); the
Household Size Cap; and the sheet's proposers as `import_proposers.resolve` answers (Quota and usage included).
Apply recomputes it (locking those Households) and refuses the preview if it differs. Reads only; never writes.
"""

from __future__ import annotations

import hashlib
import json

import sqlalchemy as sa

from . import planning_settings
from .access import AcceptReach, Reach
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


def match_existing(conn: sa.Connection, planned: list[dict], reach: Reach, accept: AcceptReach, uploader: str) -> dict[str, dict]:
    out = _match_accepted(conn, planned, reach)
    _match_proposed(conn, planned, reach, accept, uploader, out)
    return out


def _match_accepted(conn: sa.Connection, planned: list[dict], reach: Reach) -> dict[str, dict]:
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


def _pairs(contacts: list[dict]) -> set[tuple[str, str]]:
    """The phones and emails among `contacts`: the only Contacts proposals are matched by."""
    return {(c["kind"], c["value"]) for c in contacts if c["kind"] != "postal"}


def _match_proposed(conn: sa.Connection, planned: list[dict], reach: Reach, accept: AcceptReach, uploader: str, out: dict[str, dict]) -> None:
    """Steps 1 to 4 of the module docstring, and `shares`, for every group that is no accepted Household yet."""
    open_groups = [h for h in planned if not out.get(h["key"], {}).keys() & {"household", "ambiguous"}]
    named = [r.id for r in _named(conn, {h["key"] for h in open_groups}) if r.removed_at is None]
    around = _sharing(conn, set().union(*(_pairs(h["contacts"]) for h in open_groups)), named, reach, accept)
    if not around:
        return
    near = {h["key"]: [r for r in around if r["pairs"] & _pairs(h["contacts"])] for h in open_groups}
    who = {h["key"]: (h["proposer"] or {}).get("id") for h in open_groups}
    claimed = {a["household"]["id"] for a in out.values() if "household" in a}

    def claim(household: dict, found: dict) -> None:
        claimed.add(found["id"])
        contacts = _live_contacts(conn, [found["row"].id]).get(found["row"].id, [])
        answer = out.setdefault(household["key"], {})
        if found["status"] == "accepted":
            answer["household"] = _load(conn, found["row"], contacts)
        elif found["editable"] or who[household["key"]] == uploader:  # as an acceptor, or their own proposal
            answer["own"] = _load_own(conn, found, who[household["key"]], contacts)
        else:
            answer["own"] = {"locked": True}

    waiting, by_name = [], set()
    for household in open_groups:  # 1: the same proposer, the same name
        given = {contact_identity(c) for c in household["contacts"]}  # a postal address counts here, as for accepted ones
        own = [
            r for r in around
            if r["status"] == "proposed" and who[household["key"]] in r["proposers"] and name_key(r["name"]) == household["key"] and r["identities"] & given
        ]
        if len(own) > 1:
            out[household["key"]] = {"ambiguous": [{"id": r["id"], "name": r["name"]} for r in own]}
        elif own:
            claim(household, own[0])
            by_name.add(own[0]["id"])
        else:
            waiting.append(household)
    for household in waiting:
        key, pid = household["key"], who[household["key"]]
        guests = {name_key(g["name"]) for g in household["guests"]}
        linked = next(  # 2: merged or joined there under another name
            (r for r in near[key] if r["id"] not in claimed and r["proposers"].get(pid, {}).get("how") in ("merged", "joined") and guests & r["guests"]),
            None,
        )
        if linked:
            claim(household, linked)
            continue
        answer = out.setdefault(key, {})
        for row in near[key]:
            if row["status"] == "accepted":
                for pair in row["pairs"] & _pairs(household["contacts"]):
                    answer.setdefault("shares", {}).setdefault(pair, []).append(row["name"])
        proposed = [r for r in near[key] if r["status"] == "proposed"]
        own = [r for r in proposed if pid in r["proposers"]]
        if pid is None or not proposed:
            continue
        if own:  # 3
            apart = next((r for r in own if r["id"] not in by_name), None)
            if apart:
                answer["already_proposed"] = apart["name"]
        else:  # 4
            target = proposed[0]
            answer["merge"] = {
                "ids": [r["id"] for r in proposed], "name": target["name"], "proposers": [p["name"] for p in target["proposers"].values()],
                "guests": target["guests"], "contacts": target["all_pairs"], "seen": target["editable"],
            }


def _sharing(conn: sa.Connection, pairs: set[tuple[str, str]], named: list, reach: Reach, accept: AcceptReach) -> list[dict]:
    """The live Proposed Households (whoever proposed them) and the accepted ones in `reach` with one of these
    phones or emails, or among `named` (ids), oldest proposal first (`planning._live_matches`' order), with their live proposers."""
    if not pairs and not named:
        return []
    inside, inside_params = reach.clause("h")
    editable, editable_params = accept.clause("h")
    ordered = sorted(pairs)
    rows = conn.execute(
        sa.text(
            f"SELECT h.id, h.name, h.planning_status, {editable} AS editable,"
            " (SELECT min(pr.proposed_at) FROM proposals pr WHERE pr.household_id = h.id AND pr.withdrawn_at IS NULL) AS first_at"
            f" FROM households h WHERE h.removed_at IS NULL AND ({inside} OR (h.planning_status = 'proposed'"
            "  AND EXISTS (SELECT 1 FROM proposals pr WHERE pr.household_id = h.id AND pr.withdrawn_at IS NULL)))"
            " AND (h.id = ANY(:named) OR EXISTS (SELECT 1 FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
            "  WHERE hc.household_id = h.id AND hc.removed_at IS NULL"
            "  AND (c.kind, c.value) IN (SELECT * FROM unnest(CAST(:kinds AS text[]), CAST(:values AS text[])))))"
            " ORDER BY first_at, h.id"
        ),
        {"kinds": [k for k, _ in ordered], "values": [v for _, v in ordered], "named": named, **inside_params, **editable_params},
    ).all()
    if not rows:
        return []
    ids = [r.id for r in rows]
    contacts = _live_contacts(conn, ids)
    proposers: dict = {}
    for p in conn.execute(
        sa.text(
            "SELECT pr.household_id, pr.proposer_id, pr.how, u.name FROM proposals pr JOIN users u ON u.id = pr.proposer_id"
            " WHERE pr.household_id = ANY(:ids) AND pr.withdrawn_at IS NULL ORDER BY pr.proposed_at, pr.id"
        ),
        {"ids": ids},
    ):
        proposers.setdefault(p.household_id, {})[str(p.proposer_id)] = {"name": p.name, "how": p.how}
    guests: dict = {}
    for g in conn.execute(sa.text("SELECT household_id, name FROM guests WHERE household_id = ANY(:ids) AND removed_at IS NULL"), {"ids": ids}):
        guests.setdefault(g.household_id, set()).add(name_key(g.name))
    out = []
    for r in rows:
        every = _pairs(contacts.get(r.id, []))
        out.append({
            "row": r, "id": str(r.id), "name": r.name, "status": r.planning_status, "editable": r.editable, "pairs": every & pairs,
            "all_pairs": every, "identities": {contact_identity(c) for c in contacts.get(r.id, [])}, "proposers": proposers.get(r.id, {}), "guests": guests.get(r.id, set()),
        })
    return out


def _load_own(conn: sa.Connection, found: dict, proposer: str, contacts: list[dict]) -> dict:
    """A waiting proposal as the planner compares it: only the Guests this proposer added can change (`others` are
    there already, added by someone else), and a merged proposal never changes the Household's own fields."""
    own = _load(conn, found["row"], contacts, added_by=proposer)
    mine = {name_key(g["name"]) for g in own["guests"]}
    return {**own, "others": found["guests"] - mine, "merged": found["proposers"][proposer]["how"] == "merged"}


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


def _load(conn: sa.Connection, row, contacts: list[dict], added_by: str | None = None) -> dict:
    """The existing Household as the planner compares it: its fields, live Guests (those `added_by` one proposer, if
    given) and Contacts."""
    fields = conn.execute(
        sa.text("SELECT default_side, preferred_language, preferred_channel FROM households WHERE id = :id"), {"id": row.id}
    ).one()
    guests = conn.execute(
        sa.text(
            "SELECT id, name, side, diet, food_needs, access_needs, birth_date, stated_age, minor_age_erased,"
            " EXISTS (SELECT 1 FROM household_contacts hc WHERE hc.owner_guest_id = guests.id AND hc.removed_at IS NULL) AS owns_contact"
            " FROM guests WHERE household_id = :id AND removed_at IS NULL"
            " AND (CAST(:added_by AS uuid) IS NULL OR added_by_proposer = CAST(:added_by AS uuid)) ORDER BY lower(name), id"
        ),
        {"id": row.id, "added_by": added_by},
    ).all()
    return {
        "id": str(row.id), "name": row.name, "default_side": fields.default_side,
        "preferred_language": fields.preferred_language, "preferred_channel": fields.preferred_channel,
        "contacts": contacts,
        "guests": [
            {
                "id": str(g.id), "name": g.name, "side": g.side, "diet": g.diet, "food_needs": list(g.food_needs),
                "access_needs": list(g.access_needs), "birth_date": g.birth_date.isoformat() if g.birth_date else None,
                "stated_age": g.stated_age, "minor_age_erased": g.minor_age_erased, "owns_contact": g.owns_contact,
            }
            for g in guests
        ],
    }


def snapshot(conn: sa.Connection, planned: list[dict], proposers: dict[str, dict], lock: bool = False) -> str:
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
        "proposers": proposers,
        "households": _rows(conn, "SELECT to_jsonb(t) FROM households t WHERE id = ANY(:ids) ORDER BY id", ids),
        "guests": _rows(conn, "SELECT to_jsonb(t) FROM guests t WHERE household_id = ANY(:ids) ORDER BY id", ids),
        "proposals": _rows(conn, "SELECT to_jsonb(t) FROM proposals t WHERE household_id = ANY(:ids) ORDER BY id", ids),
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
