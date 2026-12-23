"""The Planning module (Spec 2.2): how a Household gets onto the guest list. One interface; each
operation checks its own rules and writes its planning-history row in the same transaction.

    planning = Planning(engine, clock)
    planning.propose(actor_id, body, enter_rsvps=False, how="direct") -> household id
    planning.edit(actor_id, household_id, body, enter_rsvps=False, reach=None)
    planning.withdraw(actor_id, household_id)
    planning.accept(actor_id, household_id, body, reach)      # body: {"proposer_id"}
    planning.reject(actor_id, household_id, body, reach)      # body: {"note"?}
    planning.mine(actor_id)                    -> {proposals, notice}      My proposals
    planning.view_own(actor_id, household_id)  -> the proposer's view (only what they added)
    planning.queue(reach)                      -> {queue}                  the Acceptance Queue, oldest first
    planning.detail(reach, household_id)       -> the acceptor's full view, with history and earlier Rejections
    planning.contact_check(kind, value)        -> [{status, by, on, household_name}]   the live duplicate warning
    planning.my_quota(person_id)               -> {quota, source, proposed, accepted, used}   "used X of Y"
    planning.quota_usage(user, everyone)       -> the Quota usage view (Admin: their proposers; Super Admin: everyone)

Quota counting is two module functions, the one place usage is defined (Bulk Import, Spec 2.3, and Change
Proposer, #131, call them too): `usage(conn, ids)` counts; `check_quota(conn, person, adding)` locks the person's
users row, counts and refuses `409 over_quota`. It runs inside the caller's write transaction, so two proposals at
once can't both take the last place. Spec 2.1's direct create calls `check_quota` as well.

`reach` is an `access.AcceptReach` (the Proposed Households the caller may accept or reject: the
one access check, read fresh on every request). `edit` without `reach` is the proposer's edit: only
the Contacts and Guests they added. Later tickets add Quota counting (#128), merge, split and join
(#129) and Change Proposer (#131) here.

Bulk Import (Spec 2.3, #146) writes a whole sheet in one transaction through `propose_on`, `edit_on` and
`accept_on`: the same operations on the caller's connection, where the person acting (the uploader, who
the history names) differs from the proposer the Household counts against. `accept_on` still asks the
acceptor's reach, so an import can never bypass Acceptance.

A Proposed Household is a `households` row with `planning_status = 'proposed'` and no Proposer yet;
its proposals are `proposals` rows (one per proposer). Households are written through `households.py`'s
internals (Contact normalisation, the Size Cap, history). Accepting sets the Proposer, `accepted_at` and
`accepted_by`; rejecting and withdrawing set the status. A Rejection's note is kept in `planning_history`.
Nothing here logs: the route layer logs ids only (ADR-021); a note is a database value, never a log field.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa

from .access import AcceptReach
from .contact_normalise import InvalidContact, normalise_email, normalise_phone
from .planning_settings import effective_quota, size_cap
from .households import (
    CONTACT_KINDS, HOUSEHOLD_FIELDS, Conflict, Households, Invalid, NeedsEnterRsvps, NotFound,
    _check, _guest_values, _household_values, _iso, _location_params, _needs_enter_rsvps, _person, _plain, _stored_location,
)

NOTE_MAX = 500
SEVERAL_NOTE = "Matched several Proposed Households; merged into the oldest."
HOW = "app"
NOTICE = "Nothing has been sent to these families yet. An Invitation goes out only after your Admin accepts a proposal."
AGE_FIELDS = ("birth_date", "stated_age")
MINOR_FIELDS = ("diet", "food_needs", "access_needs")


OVER_QUOTA_YOU = (
    "This would take you over your Invitation Quota ({used} of {quota} Households used). "
    "Ask the Super Admin to raise your Quota, or withdraw a proposal you no longer need."
)
OVER_QUOTA_THEM = (
    "This would take the proposer over their Invitation Quota ({used} of {quota} Households used). "
    "The Super Admin can raise their Quota."
)


def usage(conn: sa.Connection, ids: list) -> dict:
    """Quota usage per person, in Households (never people): their live proposals on Proposed Households plus the
    accepted Households whose Proposer they are. A merged Proposed Household counts for each live proposer until it is
    accepted, then only for the Proposer; Rejected, Withdrawn and joined proposals count nothing. {id: (proposed, accepted)}"""
    rows = conn.execute(
        sa.text(
            "SELECT u.id,"
            " (SELECT count(*) FROM proposals pr JOIN households h ON h.id = pr.household_id"
            "  WHERE pr.proposer_id = u.id AND pr.withdrawn_at IS NULL AND h.planning_status = 'proposed') AS proposed,"
            " (SELECT count(*) FROM households h WHERE h.planning_status = 'accepted' AND h.proposer_id = u.id) AS accepted"
            " FROM users u WHERE u.id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"ids": [str(i) for i in ids]},
    ).all()
    return {r.id: (r.proposed, r.accepted) for r in rows}


def check_quota(conn: sa.Connection, person_id, adding: int = 1, *, own: bool = True) -> None:
    """Refuse `409 over_quota` when `person_id`'s usage plus `adding` would exceed their Invitation Quota: for everyone,
    the Super Admin included (who raises the Quota instead). Locks the person's users row first, so concurrent writes for
    the same person queue up and each counts the other's committed row: call it in the same transaction as the write.
    `adding=0` (an Acceptance: the Household already counts as Proposed) refuses only when a lowered Quota leaves them over."""
    conn.execute(sa.text("SELECT 1 FROM users WHERE id = :id FOR UPDATE"), {"id": person_id})
    proposed, accepted = usage(conn, [person_id]).get(person_id, (0, 0))
    found = effective_quota(conn, person_id)
    quota = found["quota"] if found else 0
    used = proposed + accepted
    if used + adding > quota:
        text = (OVER_QUOTA_YOU if own else OVER_QUOTA_THEM).format(used=used, quota=quota)
        raise Conflict("over_quota", quota=quota, used=used, message=text)


def _status(row) -> str:
    """A proposer's status for a proposal: Withdrawn once they withdrew; a closed Proposed Household whose proposer
    is still live was joined to an accepted Household, and they see only "Accepted"."""
    if row.withdrawn_at:
        return "withdrawn"
    return "accepted" if row.planning_status == "withdrawn" else row.planning_status


def _note(value, errors: dict, key: str = "note") -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        errors[key] = "invalid_note"
        return None
    if len(value.strip()) > NOTE_MAX:
        errors[key] = "too_long"
        return None
    return value.strip()


def _list(body: dict, key: str, errors: dict) -> list:
    value = body.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        errors[key] = f"invalid_{key}"
        return []
    return value


def _ids(raw: list, errors: dict, key: str) -> list[uuid.UUID]:
    out = []
    for item in raw:
        try:
            out.append(uuid.UUID(str(item)))
        except ValueError:
            errors[key] = f"invalid_{key}"
    return out


class Planning:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._engine = engine
        self._clock = clock
        self._households = Households(engine, clock)

    # --- writes -----------------------------------------------------------------------------

    def propose(self, actor_id: uuid.UUID, body: dict, enter_rsvps: bool = False, how: str = "direct") -> uuid.UUID:
        return self.propose_detailed(actor_id, body, enter_rsvps, how)[0]

    def propose_detailed(self, actor_id: uuid.UUID, body: dict, enter_rsvps: bool = False, how: str = "direct") -> tuple[uuid.UUID, bool]:
        """`propose`, also saying whether the proposal was merged into a live Proposed Household (same phone or email)."""
        with self._engine.begin() as conn:
            return self.propose_on(conn, actor_id, actor_id, body, enter_rsvps, how)

    def propose_on(
        self, conn: sa.Connection, actor_id: uuid.UUID, proposer_id: uuid.UUID, body: dict, enter_rsvps: bool = False,
        how: str = "direct", *, entered: str = HOW, matches: list[uuid.UUID] | None = None, contact_required: bool = True,
    ) -> tuple[uuid.UUID, bool]:
        """`propose_detailed` on the caller's connection and transaction, by `actor_id` for `proposer_id`: the proposal, its
        Contacts and Guests and the Quota place are the proposer's; the history names the actor (except `contact_shared`, see `_merge`). `entered` is how the details
        were given (`HOWS`). `matches` are the Proposed Households to merge into, oldest first, when the caller has already
        worked them out (`[]`: never merge); None looks them up. `contact_required=False` is for a Household accepted in
        the same transaction (an Admin may add one with no Contact, Spec 2.1)."""
        errors: dict[str, str] = {}
        if not isinstance(body, dict):
            raise Invalid({"body": "invalid_body"})
        values = _household_values(body, errors, partial=False)
        note = _note(body.get("note"), errors)
        guests_in = _list(body, "guests", errors)
        contacts_in = _list(body, "contacts", errors)
        today = self._households._today()
        guests = [_guest_values(g, errors, f"guests.{i}.", values.get("default_side"), False, today) for i, g in enumerate(guests_in)]
        contacts = [Households._new_contact(c, errors, f"contacts.{i}.") for i, c in enumerate(contacts_in)]
        if contact_required and not contacts_in and "contacts" not in errors:
            errors["contacts"] = "required"
        _check(errors)
        _needs_enter_rsvps(guests, enter_rsvps)
        now = self._clock()
        check_quota(conn, proposer_id, 1, own=proposer_id == actor_id)
        if matches is None:
            matches = self._live_matches(conn, [(kind, value["value"]) for kind, value, _ in contacts if kind != "postal"])
        if matches:
            return self._merge(conn, actor_id, matches, contacts, guests, note, now, proposer_id, entered), True
        household_id = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO households (id, name, default_side, preferred_language, preferred_channel, home_city,"
                " home_lat, home_lng, created_by, created_at, updated_at, planning_status)"
                " VALUES (:id, :name, :default_side, :preferred_language, :preferred_channel, :home_city,"
                " :home_lat, :home_lng, :actor, :now, :now, 'proposed')"
            ),
            {"id": household_id, "actor": actor_id, "now": now, **values, **_location_params(values["home_location"])},
        )
        Households._record(conn, household_id, actor_id, entered, "household_created", {k: [None, v] for k, v in values.items()}, now)
        self._households.add_guests(conn, household_id, actor_id, entered, guests, now, proposer=proposer_id)
        for kind, value, apps in contacts:
            contact_id = Households._link(conn, household_id, actor_id, kind, value, apps, None, now, proposer=proposer_id)
            Households._record_contact_added(conn, household_id, actor_id, entered, kind, value, apps, None, now, contact_id)
        conn.execute(
            sa.text(
                "INSERT INTO proposals (id, household_id, proposer_id, note, proposed_at, how)"
                " VALUES (:id, :h, :proposer, :note, :now, :how)"
            ),
            {"id": uuid.uuid4(), "h": household_id, "proposer": proposer_id, "note": note, "now": now, "how": how},
        )
        self._history(conn, household_id, "proposed", actor_id, [proposer_id], note, now)
        return household_id, False

    # --- merge, split and join (#129) -----------------------------------------------------------

    @staticmethod
    def _live_matches(conn, pairs: list[tuple[str, str]]) -> list[uuid.UUID]:
        """The live Proposed Households with a Contact of one of these (kind, normalised value) pairs, oldest first.
        Only phone numbers and email addresses: names and postal addresses never match."""
        if not pairs:
            return []
        rows = conn.execute(
            sa.text(
                "SELECT h.id, (SELECT min(pr.proposed_at) FROM proposals pr WHERE pr.household_id = h.id AND pr.withdrawn_at IS NULL) AS first_at"
                " FROM households h WHERE h.planning_status = 'proposed' AND h.removed_at IS NULL"
                " AND EXISTS (SELECT 1 FROM proposals pr WHERE pr.household_id = h.id AND pr.withdrawn_at IS NULL)"
                " AND EXISTS (SELECT 1 FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                "  WHERE hc.household_id = h.id AND hc.removed_at IS NULL AND c.kind IN ('phone', 'email')"
                "  AND (c.kind, c.value) IN (SELECT * FROM unnest(CAST(:kinds AS text[]), CAST(:values AS text[]))))"
                " ORDER BY first_at, h.id"
            ),
            {"kinds": [k for k, _ in pairs], "values": [v for _, v in pairs]},
        ).all()
        return [r.id for r in rows]

    def _merge(self, conn, actor_id, matches: list, contacts: list, guests: list[dict], note, now, proposer_id, entered=HOW) -> uuid.UUID:
        """Add `proposer_id` as a proposer on the oldest match, with their new Contacts and Guests (a Guest whose name matches
        one already there, ignoring capitals, isn't added twice). Several matches: the oldest, flagged for the Admin.
        `actor_id` is who did it (the proposer, or Bulk Import's uploader)."""
        target = matches[0]
        conn.execute(sa.text("SELECT 1 FROM households WHERE id = :id FOR UPDATE"), {"id": target})
        for found in matches:
            if conn.execute(
                sa.text("SELECT 1 FROM proposals WHERE household_id = :h AND proposer_id = :p AND withdrawn_at IS NULL"),
                {"h": found, "p": proposer_id},
            ).first():
                raise Conflict("already_proposed")
        conn.execute(
            sa.text(
                "INSERT INTO proposals (id, household_id, proposer_id, note, proposed_at, how)"
                " VALUES (:id, :h, :p, :note, :now, 'merged')"
                " ON CONFLICT (household_id, proposer_id) DO UPDATE SET note = :note, proposed_at = :now, withdrawn_at = NULL, how = 'merged'"
            ),
            {"id": uuid.uuid4(), "h": target, "p": proposer_id, "note": note, "now": now},
        )
        for kind, value, apps in contacts:
            contact_id = None
            if kind != "postal":
                contact_id = conn.execute(
                    sa.text(
                        "SELECT c.id FROM contacts c JOIN household_contacts hc ON hc.contact_id = c.id AND hc.removed_at IS NULL"
                        " WHERE c.kind = :kind AND c.value = :value AND hc.household_id = :h"
                    ),
                    {"kind": kind, "value": value["value"], "h": target},
                ).scalar()
            if contact_id is not None:
                # The Contact that matched: already there, so this proposer shares it. The entry's actor is the proposer
                # even when Bulk Import wrote it: views and `split` read who shares a Contact from it.
                Households._record(conn, target, proposer_id, entered, "contact_shared", {}, now, contact_id=contact_id)
                continue
            new_id = Households._link(conn, target, actor_id, kind, value, apps, None, now, proposer=proposer_id)
            Households._record_contact_added(conn, target, actor_id, entered, kind, value, apps, None, now, new_id)
        have = {r.name.casefold() for r in conn.execute(sa.text("SELECT name FROM guests WHERE household_id = :h AND removed_at IS NULL"), {"h": target})}
        fresh = []
        for g in guests:
            if g["name"].casefold() not in have:
                have.add(g["name"].casefold())
                fresh.append(g)
        self._households.add_guests(conn, target, actor_id, entered, fresh, now, proposer=proposer_id)
        self._history(conn, target, "merged", actor_id, [proposer_id], SEVERAL_NOTE if len(matches) > 1 else None, now)
        return target

    def split(self, actor_id, household_id, body: dict, reach: AcceptReach) -> uuid.UUID:
        """Move the chosen proposers, with the Contacts and Guests they added, to a new Proposed Household. The acceptor must
        be able to accept for every proposer moved; at least one proposer stays. A Contact two proposers share serves both."""
        errors: dict[str, str] = {}
        raw = body.get("proposer_ids") if isinstance(body, dict) else None
        if not isinstance(raw, list) or not raw:
            errors["proposer_ids"] = "required"
        _check(errors)
        chosen = _ids(raw, errors, "proposer_ids")
        _check(errors)
        chosen = list(dict.fromkeys(chosen))
        now = self._clock()
        with self._engine.begin() as conn:
            self._lock_decidable(conn, household_id, reach)
            live = self._live_proposers(conn, household_id)
            ok_sql, ok_params = reach.proposers_clause("pu")
            allowed = {
                r.id
                for r in conn.execute(
                    sa.text(f"SELECT pu.id FROM users pu WHERE pu.id = ANY(CAST(:ids AS uuid[])) AND {ok_sql}"),
                    {"ids": [str(i) for i in chosen], **ok_params},
                )
            }
            if any(c not in live or c not in allowed for c in chosen):
                raise Invalid({"proposer_ids": "not_a_proposer"})
            if set(chosen) >= set(live):
                raise Invalid({"proposer_ids": "all_proposers"})
            new_id = uuid.uuid4()
            conn.execute(
                sa.text(
                    "INSERT INTO households (id, name, default_side, preferred_language, preferred_channel, home_city, home_lat,"
                    " home_lng, created_by, created_at, updated_at, planning_status)"
                    " SELECT :new, name, default_side, preferred_language, preferred_channel, home_city, home_lat, home_lng,"
                    " :actor, :now, :now, 'proposed' FROM households WHERE id = :old"
                ),
                {"new": new_id, "old": household_id, "actor": actor_id, "now": now},
            )
            moving = {"old": household_id, "new": new_id, "ids": [str(c) for c in chosen]}
            conn.execute(
                sa.text("UPDATE proposals SET household_id = :new WHERE household_id = :old AND proposer_id = ANY(CAST(:ids AS uuid[]))"),
                moving,
            )
            conn.execute(
                sa.text(
                    "UPDATE household_contacts SET household_id = :new, updated_at = now() WHERE household_id = :old"
                    " AND removed_at IS NULL AND added_by_proposer = ANY(CAST(:ids AS uuid[]))"
                ),
                moving,
            )
            conn.execute(
                sa.text(
                    "UPDATE guests SET household_id = :new, updated_at = now() WHERE household_id = :old"
                    " AND removed_at IS NULL AND added_by_proposer = ANY(CAST(:ids AS uuid[]))"
                ),
                moving,
            )
            self._share_after_split(conn, household_id, new_id, now)
            self._history(conn, household_id, "split", actor_id, [p for p in live if p not in chosen], None, now)
            self._history(conn, new_id, "split", actor_id, chosen, None, now)
        return new_id

    @staticmethod
    def _share_after_split(conn, old, new, now) -> None:
        """A Contact two proposers share stays with each family that has one of them; one a family no longer has a proposer
        for is let go. Sharing is recorded as `contact_shared` Household history (actor = the proposer who typed it)."""
        shared = conn.execute(
            sa.text("SELECT DISTINCT contact_id FROM household_history WHERE household_id = :h AND action = 'contact_shared'"), {"h": old}
        ).all()
        for (contact_id,) in shared:
            sharers = [r.actor_id for r in conn.execute(
                sa.text("SELECT DISTINCT actor_id FROM household_history WHERE household_id = :h AND action = 'contact_shared' AND contact_id = :c"),
                {"h": old, "c": contact_id},
            )]
            adder = conn.execute(
                sa.text("SELECT added_by_proposer FROM household_contacts WHERE contact_id = :c AND household_id IN (:a, :b) AND removed_at IS NULL"),
                {"c": contact_id, "a": old, "b": new},
            ).scalar()
            parties = [p for p in [adder, *sharers] if p is not None]
            for target in (old, new):
                here = {r.proposer_id for r in conn.execute(
                    sa.text("SELECT proposer_id FROM proposals WHERE household_id = :h AND withdrawn_at IS NULL"), {"h": target}
                )}
                mine = [p for p in parties if p in here]
                link = conn.execute(
                    sa.text("SELECT id FROM household_contacts WHERE household_id = :h AND contact_id = :c AND removed_at IS NULL"),
                    {"h": target, "c": contact_id},
                ).scalar()
                if mine and link is None:
                    conn.execute(
                        sa.text(
                            "INSERT INTO household_contacts (id, household_id, contact_id, created_by, created_at, updated_at, added_by_proposer)"
                            " VALUES (:id, :h, :c, :by, :now, :now, :by)"
                        ),
                        {"id": uuid.uuid4(), "h": target, "c": contact_id, "by": mine[0], "now": now},
                    )
                if target == new:
                    for sharer in sharers:
                        if sharer in here:
                            conn.execute(
                                sa.text(
                                    "INSERT INTO household_history (id, household_id, contact_id, actor_id, how, action, changes, at)"
                                    " VALUES (:id, :h, :c, :a, 'app', 'contact_shared', '{}', :now)"
                                ),
                                {"id": uuid.uuid4(), "h": new, "c": contact_id, "a": sharer, "now": now},
                            )
                if not mine and link is not None:
                    conn.execute(sa.text("UPDATE household_contacts SET removed_at = :now WHERE id = :id"), {"now": now, "id": link})

    def join(self, actor_id, household_id, body: dict, reach: AcceptReach) -> uuid.UUID:
        """Join the proposers of a Proposed Household to an accepted Household that shares a Contact with it: each is recorded
        as an extra proposer there (`joined`), sees only "Accepted", and nothing counts against their Quota. Returns the accepted
        Household. The Proposed Household is closed (`withdrawn`, its proposers' rows left live: that is how a join reads)."""
        errors: dict[str, str] = {}
        raw = body.get("household_id") if isinstance(body, dict) else None
        target = None
        if raw is None:
            errors["household_id"] = "required"
        else:
            try:
                target = uuid.UUID(str(raw))
            except ValueError:
                errors["household_id"] = "not_a_flagged_household"
        _check(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            self._lock_decidable(conn, household_id, reach)
            if target not in [h["id"] for h in self._shared_accepted(conn, household_id)]:
                raise Invalid({"household_id": "not_a_flagged_household"})
            live = self._live_proposers(conn, household_id)
            ok_sql, ok_params = reach.proposers_clause("pu")
            allowed = {
                r.id for r in conn.execute(
                    sa.text(f"SELECT pu.id FROM users pu WHERE pu.id = ANY(CAST(:ids AS uuid[])) AND {ok_sql}"),
                    {"ids": [str(i) for i in live], **ok_params},
                )
            }
            if set(live) - allowed:
                raise Conflict("split_first")
            conn.execute(sa.text("SELECT 1 FROM households WHERE id = :id FOR UPDATE"), {"id": target})
            for proposer in live:
                conn.execute(
                    sa.text(
                        "INSERT INTO proposals (id, household_id, proposer_id, proposed_at, how) VALUES (:id, :h, :p, :now, 'joined')"
                        " ON CONFLICT (household_id, proposer_id) DO NOTHING"
                    ),
                    {"id": uuid.uuid4(), "h": target, "p": proposer, "now": now},
                )
            conn.execute(sa.text("UPDATE households SET planning_status = 'withdrawn', updated_at = :now WHERE id = :id"), {"now": now, "id": household_id})
            self._history(conn, household_id, "joined", actor_id, live, None, now)
            self._history(conn, target, "joined", actor_id, live, None, now)
        return target

    @staticmethod
    def _shared_accepted(conn, household_id) -> list[dict]:
        """The accepted Households sharing a phone number or email address with this Proposed Household (acceptors only)."""
        return [
            {"id": r.id, "name": r.name}
            for r in conn.execute(
                sa.text(
                    "SELECT DISTINCT a.id, a.name FROM household_contacts mc JOIN contacts c ON c.id = mc.contact_id AND c.kind IN ('phone', 'email')"
                    " JOIN household_contacts ac ON ac.contact_id = c.id AND ac.removed_at IS NULL"
                    " JOIN households a ON a.id = ac.household_id AND a.planning_status = 'accepted' AND a.removed_at IS NULL"
                    " WHERE mc.household_id = :h AND mc.removed_at IS NULL ORDER BY a.name, a.id"
                ),
                {"h": household_id},
            )
        ]

    def edit(self, actor_id, household_id, body: dict, enter_rsvps: bool = False, reach: AcceptReach | None = None) -> None:
        with self._engine.begin() as conn:
            self.edit_on(conn, actor_id, household_id, body, enter_rsvps, reach)

    def edit_on(
        self, conn: sa.Connection, actor_id, household_id, body: dict, enter_rsvps: bool = False, reach: AcceptReach | None = None,
        *, on_behalf_of: uuid.UUID | None = None, entered: str = HOW,
    ) -> None:
        """`edit` on the caller's connection and transaction. With `reach` and `on_behalf_of` (Bulk Import), an acceptor
        changes a proposer's own part: only what that proposer added, and what is new counts as added by them."""
        errors: dict[str, str] = {}
        if not isinstance(body, dict):
            raise Invalid({"body": "invalid_body"})
        values = _household_values(body, errors, partial=True)
        new_note = _note(body.get("note"), errors) if "note" in body and reach is None else None
        add_contacts = [Households._new_contact(c, errors, f"add_contacts.{i}.") for i, c in enumerate(_list(body, "add_contacts", errors))]
        remove_contacts = _ids(_list(body, "remove_contacts", errors), errors, "remove_contacts")
        today = self._households._today()
        add_guests = [_guest_values(g, errors, f"add_guests.{i}.", values.get("default_side"), False, today) for i, g in enumerate(_list(body, "add_guests", errors))]
        update_guests = []
        for i, g in enumerate(_list(body, "update_guests", errors)):
            raw = g if isinstance(g, dict) else {}
            ids = _ids([raw.get("id")], errors, f"update_guests.{i}.id")
            found = _guest_values(raw, errors, f"update_guests.{i}.", None, True, today)
            if ids and found:
                update_guests.append((ids[0], found))
            elif ids:
                errors[f"update_guests.{i}"] = "nothing_to_change"
        remove_guests = _ids(_list(body, "remove_guests", errors), errors, "remove_guests")
        if not (values or "note" in body or add_contacts or remove_contacts or add_guests or update_guests or remove_guests) and not errors:
            errors["body"] = "nothing_to_change"
        _check(errors)
        _needs_enter_rsvps([*add_guests, *(v for _, v in update_guests)], enter_rsvps)
        now = self._clock()
        row = conn.execute(
            sa.text(
                "SELECT planning_status, name, default_side, preferred_language, preferred_channel, home_city, home_lat, home_lng"
                " FROM households WHERE id = :id FOR UPDATE"
            ),
            {"id": household_id},
        ).one_or_none()
        if row is None:
            raise NotFound
        mine = None
        if reach is not None:
            clause, params = reach.clause("h", decided=True)
            if conn.execute(sa.text(f"SELECT 1 FROM households h WHERE h.id = :id AND {clause}"), {"id": household_id, **params}).first() is None:
                raise NotFound
        if reach is None or on_behalf_of is not None:
            mine = on_behalf_of or actor_id
            own = conn.execute(
                sa.text("SELECT withdrawn_at FROM proposals WHERE household_id = :h AND proposer_id = :p"),
                {"h": household_id, "p": mine},
            ).one_or_none()
            if own is None:
                raise NotFound
            if own.withdrawn_at is not None:
                raise Conflict("not_proposed")
        if row.planning_status != "proposed":
            raise Conflict("not_proposed")
        changed = False
        for g in add_guests:
            if g.get("side") is None:
                g["side"] = values.get("default_side") or row.default_side
        current = {k: getattr(row, k) for k in HOUSEHOLD_FIELDS if k != "home_location"}
        current["home_location"] = _stored_location(row)
        changes = {k: [current[k], v] for k, v in values.items() if current[k] != v}
        if changes:
            new = {k: v[1] for k, v in changes.items()}
            if "home_location" in new:
                new.update(_location_params(new.pop("home_location")))
            sets = ", ".join(f"{k} = :{k}" for k in new)
            conn.execute(sa.text(f"UPDATE households SET {sets}, updated_at = :now WHERE id = :id"), {"id": household_id, "now": now, **new})
            Households._record(conn, household_id, actor_id, entered, "household_changed", changes, now)
            changed = True
        if reach is None and "note" in body:
            old = conn.execute(sa.text("SELECT note FROM proposals WHERE household_id = :h AND proposer_id = :p"), {"h": household_id, "p": actor_id}).scalar()
            if old != new_note:
                conn.execute(sa.text("UPDATE proposals SET note = :n WHERE household_id = :h AND proposer_id = :p"), {"n": new_note, "h": household_id, "p": actor_id})
                changed = True
        for contact_id in remove_contacts:
            link = conn.execute(
                sa.text(
                    "SELECT hc.id AS link_id, c.kind, c.value, c.address_lines, c.city, c.postal_code, c.country"
                    " FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                    " WHERE hc.household_id = :h AND hc.contact_id = :c AND hc.removed_at IS NULL"
                    " AND (CAST(:mine AS uuid) IS NULL OR hc.added_by_proposer = :mine) FOR UPDATE OF hc"
                ),
                {"h": household_id, "c": contact_id, "mine": mine},
            ).one_or_none()
            if link is None:
                raise NotFound
            Households._unlink(conn, link.link_id, actor_id, now)
            old = {"value": link.value} if link.kind != "postal" else {f: getattr(link, f) for f in ("address_lines", "city", "postal_code", "country")}
            Households._record(conn, household_id, actor_id, entered, "contact_removed", {k: [v, None] for k, v in old.items()}, now, contact_id=contact_id)
            changed = True
        for kind, value, apps in add_contacts:
            contact_id = Households._link(conn, household_id, actor_id, kind, value, apps, None, now, proposer=mine)
            Households._record_contact_added(conn, household_id, actor_id, entered, kind, value, apps, None, now, contact_id)
            changed = True
        for guest_id in remove_guests:
            self._own_guest(conn, household_id, guest_id, mine)
            conn.execute(sa.text("UPDATE guests SET removed_at = :now, removed_by = :a, updated_at = :now WHERE id = :id"), {"id": guest_id, "now": now, "a": actor_id})
            Households._record(conn, household_id, actor_id, entered, "guest_removed", {"removed": [False, True]}, now, guest_id=guest_id)
            changed = True
        for guest_id, found in update_guests:
            old = self._own_guest(conn, household_id, guest_id, mine)
            diff = {k: [getattr(old, k), v] for k, v in found.items() if getattr(old, k) != v}
            if diff:
                sets = ", ".join(f"{k} = :{k}" for k in diff)
                conn.execute(
                    sa.text(f"UPDATE guests SET {sets}, details_entered_by = :a, details_entered_how = :how, details_entered_at = :now, updated_at = :now WHERE id = :id"),
                    {"id": guest_id, "now": now, "a": actor_id, "how": entered, **{k: v[1] for k, v in diff.items()}},
                )
                Households._record(conn, household_id, actor_id, entered, "guest_changed", diff, now, guest_id=guest_id)
                changed = True
        if add_guests:
            self._households.add_guests(conn, household_id, actor_id, entered, add_guests, now, proposer=mine)
            changed = True
        live = conn.execute(
            sa.text("SELECT count(*) FROM household_contacts WHERE household_id = :h AND removed_at IS NULL"), {"h": household_id}
        ).scalar_one()
        if live == 0:
            raise Invalid({"contacts": "required"})
        if changed:
            self._history(conn, household_id, "edited", actor_id, self._live_proposers(conn, household_id), None, now)

    @staticmethod
    def _own_guest(conn, household_id, guest_id, mine):
        found = conn.execute(
            sa.text(
                "SELECT name, side, diet, food_needs, access_needs, staff_note, birth_date, stated_age FROM guests"
                " WHERE id = :g AND household_id = :h AND removed_at IS NULL"
                " AND (CAST(:mine AS uuid) IS NULL OR added_by_proposer = :mine) FOR UPDATE"
            ),
            {"g": guest_id, "h": household_id, "mine": mine},
        ).one_or_none()
        if found is None:
            raise NotFound
        return found

    def withdraw(self, actor_id, household_id) -> None:
        now = self._clock()
        with self._engine.begin() as conn:
            status = conn.execute(sa.text("SELECT planning_status FROM households WHERE id = :id FOR UPDATE"), {"id": household_id}).scalar()
            own = conn.execute(
                sa.text("SELECT withdrawn_at FROM proposals WHERE household_id = :h AND proposer_id = :p FOR UPDATE"),
                {"h": household_id, "p": actor_id},
            ).one_or_none()
            if status is None or own is None:
                raise NotFound
            if status != "proposed" or own.withdrawn_at is not None:
                raise Conflict("not_proposed")
            conn.execute(
                sa.text("UPDATE proposals SET withdrawn_at = :now WHERE household_id = :h AND proposer_id = :p"),
                {"now": now, "h": household_id, "p": actor_id},
            )
            if not self._live_proposers(conn, household_id):
                conn.execute(sa.text("UPDATE households SET planning_status = 'withdrawn', updated_at = :now WHERE id = :id"), {"now": now, "id": household_id})
            self._history(conn, household_id, "withdrawn", actor_id, [actor_id], None, now)

    def accept(self, actor_id, household_id, body: dict, reach: AcceptReach) -> None:
        with self._engine.begin() as conn:
            self.accept_on(conn, actor_id, household_id, body, reach)

    def accept_on(self, conn: sa.Connection, actor_id, household_id, body: dict, reach: AcceptReach) -> None:
        """`accept` on the caller's connection and transaction."""
        errors: dict[str, str] = {}
        raw = body.get("proposer_id") if isinstance(body, dict) else None
        chosen = None
        if raw is None:
            errors["proposer_id"] = "required"
        else:
            try:
                chosen = uuid.UUID(str(raw))
            except ValueError:
                errors["proposer_id"] = "not_a_proposer"
        _check(errors)
        now = self._clock()
        self._lock_decidable(conn, household_id, reach)
        ok_sql, ok_params = reach.proposers_clause("pu")
        allowed = conn.execute(
            sa.text(
                "SELECT 1 FROM proposals pr JOIN users pu ON pu.id = pr.proposer_id"
                f" WHERE pr.household_id = :h AND pr.proposer_id = :chosen AND pr.withdrawn_at IS NULL AND {ok_sql}"
            ),
            {"h": household_id, "chosen": chosen, **ok_params},
        ).first()
        if allowed is None:
            raise Invalid({"proposer_id": "not_a_proposer"})
        check_quota(conn, chosen, 0, own=chosen == actor_id)
        proposers = self._live_proposers(conn, household_id)
        conn.execute(
            sa.text(
                "UPDATE households SET planning_status = 'accepted', proposer_id = :p, accepted_by = :actor,"
                " accepted_at = :now, updated_at = :now WHERE id = :id"
            ),
            {"p": chosen, "actor": actor_id, "now": now, "id": household_id},
        )
        self._history(conn, household_id, "accepted", actor_id, proposers, None, now)
        from . import invitations  # Spec 3.3 builds on this module; imported here, not at the top

        invitations.apply_default_invitations(conn, household_id, actor_id, now)  # in this transaction: its failure fails the Acceptance

    def reject(self, actor_id, household_id, body: dict, reach: AcceptReach) -> None:
        errors: dict[str, str] = {}
        note = _note(body.get("note") if isinstance(body, dict) else None, errors)
        _check(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            self._lock_decidable(conn, household_id, reach)
            proposers = self._live_proposers(conn, household_id)
            conn.execute(sa.text("UPDATE households SET planning_status = 'rejected', updated_at = :now WHERE id = :id"), {"now": now, "id": household_id})
            self._history(conn, household_id, "rejected", actor_id, proposers, note, now)

    # --- reads ------------------------------------------------------------------------------

    def mine(self, actor_id) -> dict:
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.planning_status, pr.withdrawn_at, pr.note, pr.proposed_at,"
                    " (SELECT max(ph.at) FROM planning_history ph WHERE ph.household_id = h.id) AS changed,"
                    " (SELECT ph.note FROM planning_history ph WHERE ph.household_id = h.id AND ph.event = 'rejected'"
                    "  ORDER BY ph.seq DESC LIMIT 1) AS rejection_note,"
                    " (SELECT count(*) FROM guests g WHERE g.household_id = h.id AND g.removed_at IS NULL"
                    "  AND g.added_by_proposer = pr.proposer_id) AS guest_count,"
                    " (SELECT count(*) FROM proposals o WHERE o.household_id = h.id AND o.withdrawn_at IS NULL) AS live_proposers"
                    " FROM proposals pr JOIN households h ON h.id = pr.household_id"
                    " WHERE pr.proposer_id = :me AND pr.how <> 'joined' ORDER BY pr.proposed_at DESC, h.id"
                ),
                {"me": actor_id},
            ).all()
        proposals = []
        for r in rows:
            status = _status(r)
            item = {
                "id": str(r.id), "name": r.name, "status": status, "merged": status == "proposed" and r.live_proposers > 1,
                "changed_at": _iso(r.withdrawn_at if r.withdrawn_at else r.changed), "proposed_at": _iso(r.proposed_at),
            }
            if item["merged"]:  # the other proposers' names only: nothing they added
                with self._engine.connect() as conn:
                    item["other_proposers"] = [p["name"] for p in self._proposer_names(conn, r.id) if p["id"] != str(actor_id)]
            if status in ("proposed", "rejected", "withdrawn"):
                item.update(note=r.note, guest_count=r.guest_count)
            if status == "rejected":
                item["rejection_note"] = r.rejection_note
            proposals.append(item)
        return {"proposals": proposals, "notice": NOTICE, "quota": self.my_quota(actor_id)}

    def my_quota(self, person_id) -> dict:
        """"Used X of Y" for one proposer: their Quota (own or their Role's default), and what counts against it."""
        with self._engine.connect() as conn:
            found = effective_quota(conn, person_id) or {"quota": 0, "source": None}
            proposed, accepted = usage(conn, [person_id]).get(person_id, (0, 0))
        return {**found, "proposed": proposed, "accepted": accepted, "used": proposed + accepted}

    def quota_usage(self, user, everyone: bool) -> dict:
        """The Quota usage view. `everyone` (Accept for Anyone: the Super Admin): every proposer, the totals and the
        worst-case headcount (Quotas added up times the Household Size Cap). Otherwise the person and the Inviters who
        report to them now. A deactivated person shows only while something of theirs still counts."""
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT u.id, u.name, u.role, u.active FROM users u WHERE u.role IN ('super_admin', 'admin', 'inviter')"
                    " AND (:everyone OR u.id = :me OR (u.role = 'inviter' AND u.reports_to = :me))"
                    " ORDER BY lower(u.name), u.id"
                ),
                {"everyone": everyone, "me": user.id},
            ).all()
            counts = usage(conn, [r.id for r in rows])
            quotas = {r.id: effective_quota(conn, r.id) for r in rows}
            cap = size_cap(conn)
        people = []
        for r in rows:
            proposed, accepted = counts.get(r.id, (0, 0))
            if not r.active and proposed + accepted == 0:
                continue
            people.append({
                "id": str(r.id), "name": r.name, "role": r.role, "active": r.active, "quota": quotas[r.id]["quota"],
                "source": quotas[r.id]["source"], "proposed": proposed, "accepted": accepted, "used": proposed + accepted,
            })
        counted = [p for p in people if p["active"]]
        totals = {key: sum(p[key] for p in counted) for key in ("quota", "proposed", "accepted", "used")}
        view = {"scope": "everyone" if everyone else "mine", "people": people, "totals": totals}
        if everyone:
            view["worst_case"] = {"quotas": totals["quota"], "size_cap": cap, "guests": totals["quota"] * cap}
        return view

    def view_own(self, actor_id, household_id) -> dict:
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.default_side, h.preferred_language, h.preferred_channel, h.home_city, h.home_lat,"
                    " h.home_lng, h.planning_status, pr.withdrawn_at, pr.note, pr.proposed_at,"
                    " (SELECT max(ph.at) FROM planning_history ph WHERE ph.household_id = h.id) AS changed"
                    " FROM proposals pr JOIN households h ON h.id = pr.household_id"
                    " WHERE pr.proposer_id = :me AND h.id = :id"
                ),
                {"me": actor_id, "id": household_id},
            ).one_or_none()
            if row is None:
                raise NotFound
            status = _status(row)
            if status == "accepted" or status == "rejected" or status == "withdrawn":
                out = {"id": str(row.id), "name": row.name, "status": status, "changed_at": _iso(row.withdrawn_at or row.changed), "notice": NOTICE}
                if status == "rejected":
                    out["rejection_note"] = conn.execute(
                        sa.text("SELECT note FROM planning_history WHERE household_id = :id AND event = 'rejected' ORDER BY seq DESC LIMIT 1"),
                        {"id": household_id},
                    ).scalar()
                return out
            out = self._household_view(conn, row, status, mine=actor_id)
            out["note"] = row.note
            out["proposed_at"] = _iso(row.proposed_at)
            names = self._proposer_names(conn, household_id)
            out["proposers"] = [{"id": p["id"], "name": p["name"], "you": p["id"] == str(actor_id)} for p in names]
            out["merged"] = len(names) > 1
            out["notice"] = NOTICE
        return out

    def queue(self, reach: AcceptReach) -> dict:
        clause, params = reach.clause("h")
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.default_side, (SELECT min(pr.proposed_at) FROM proposals pr"
                    "  WHERE pr.household_id = h.id AND pr.withdrawn_at IS NULL) AS first_at,"
                    " (SELECT count(*) FROM guests g WHERE g.household_id = h.id AND g.removed_at IS NULL) AS guest_count"
                    f" FROM households h WHERE {clause} ORDER BY first_at, h.id LIMIT 200"
                ),
                params,
            ).all()
            queue = [
                {
                    "id": str(r.id), "name": r.name, "default_side": r.default_side, "proposed_at": _iso(r.first_at),
                    "guest_count": r.guest_count, "proposers": [{"id": p["id"], "name": p["name"]} for p in self._proposer_names(conn, r.id)],
                    "flags": self._flags(conn, r.id),
                }
                for r in rows
            ]
        return {"queue": queue}

    def detail(self, reach: AcceptReach, household_id) -> dict:
        """The acceptor's view, also once decided (its history shows what happened)."""
        clause, params = reach.clause("h", decided=True)
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.default_side, h.preferred_language, h.preferred_channel, h.home_city, h.home_lat,"
                    f" h.home_lng, h.planning_status FROM households h WHERE h.id = :id AND {clause}"
                ),
                {"id": household_id, **params},
            ).one_or_none()
            if row is None:
                raise NotFound
            out = self._household_view(conn, row, row.planning_status, mine=None)
            out["proposers"] = self._proposer_names(conn, household_id)
            ok_sql, ok_params = reach.proposers_clause("pu")
            may = {
                str(r.id)
                for r in conn.execute(
                    sa.text(f"SELECT pu.id FROM users pu WHERE pu.id = ANY(CAST(:ids AS uuid[])) AND {ok_sql}"),
                    {"ids": [p["id"] for p in out["proposers"]], **ok_params},
                )
            }
            for p in out["proposers"]:
                p["may_accept_for"] = p["id"] in may
            out["flags"] = self._flags(conn, household_id)
            out["shares_with_accepted"] = [{"id": str(h["id"]), "name": h["name"]} for h in self._shared_accepted(conn, household_id)] if row.planning_status == "proposed" else []
            out["history"] = [
                {
                    "event": h.event, "at": _iso(h.at), "note": h.note, "actor": _person(h.actor_id, h.actor_name),
                    "proposers": [{"id": str(u), "name": n} for u, n in zip(h.proposers, self._names(conn, h.proposers))],
                }
                for h in conn.execute(
                    sa.text(
                        "SELECT ph.event, ph.at, ph.note, ph.actor_id, a.name AS actor_name, ph.proposers FROM planning_history ph"
                        " LEFT JOIN users a ON a.id = ph.actor_id WHERE ph.household_id = :id ORDER BY ph.seq"
                    ),
                    {"id": household_id},
                )
            ]
            out["earlier_rejections"] = [
                {"at": _iso(r.at), "note": r.note, "by": _person(r.actor_id, r.actor_name)}
                for r in conn.execute(
                    sa.text(
                        "SELECT DISTINCT ON (ph.household_id) ph.household_id, ph.at, ph.note, ph.actor_id, a.name AS actor_name"
                        " FROM planning_history ph JOIN households o ON o.id = ph.household_id AND o.planning_status = 'rejected'"
                        " LEFT JOIN users a ON a.id = ph.actor_id"
                        " WHERE ph.event = 'rejected' AND o.id <> :id AND EXISTS ("
                        "  SELECT 1 FROM household_contacts oc JOIN household_contacts mc ON mc.contact_id = oc.contact_id"
                        "  JOIN contacts c ON c.id = oc.contact_id AND c.kind IN ('phone', 'email')"
                        "  WHERE oc.household_id = o.id AND oc.removed_at IS NULL AND mc.household_id = :id AND mc.removed_at IS NULL)"
                        " ORDER BY ph.household_id, ph.seq DESC"
                    ),
                    {"id": household_id},
                )
            ]
            out["earlier_rejections"].sort(key=lambda r: r["at"])
        return out

    def contact_check(self, kind: str, raw) -> list[dict]:
        if not kind and not raw:  # nothing typed yet: nothing to warn about
            return []
        if kind not in ("phone", "email"):
            raise Invalid({"kind": "invalid_kind"})
        try:
            value = normalise_phone(raw) if kind == "phone" else normalise_email(raw)
        except InvalidContact:
            return []
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT h.name, h.planning_status,"
                    " CASE WHEN h.planning_status = 'accepted' THEN h.accepted_at ELSE fp.proposed_at END AS on_at,"
                    " CASE WHEN h.planning_status = 'accepted' THEN h.proposer_id ELSE fp.proposer_id END AS by_id,"
                    " u.name AS by_name"
                    " FROM contacts c JOIN household_contacts hc ON hc.contact_id = c.id AND hc.removed_at IS NULL"
                    " JOIN households h ON h.id = hc.household_id AND h.removed_at IS NULL"
                    " LEFT JOIN LATERAL (SELECT proposer_id, proposed_at FROM proposals p WHERE p.household_id = h.id"
                    "  AND p.withdrawn_at IS NULL ORDER BY p.proposed_at, p.id LIMIT 1) fp ON h.planning_status = 'proposed'"
                    " LEFT JOIN users u ON u.id = CASE WHEN h.planning_status = 'accepted' THEN h.proposer_id ELSE fp.proposer_id END"
                    " WHERE c.kind = :kind AND c.value = :value AND h.planning_status IN ('proposed', 'accepted')"
                    " ORDER BY on_at, h.id"
                ),
                {"kind": kind, "value": value},
            ).all()
        return [
            {"status": r.planning_status, "by": _person(r.by_id, r.by_name), "on": _iso(r.on_at), "household_name": r.name}
            for r in rows
        ]

    # --- internals --------------------------------------------------------------------------

    @staticmethod
    def _history(conn, household_id, event, actor_id, proposers, note, at) -> None:
        conn.execute(
            sa.text(
                "INSERT INTO planning_history (id, household_id, event, actor_id, proposers, note, at)"
                " VALUES (:id, :h, :event, :actor, :proposers, :note, :at)"
            ),
            {"id": uuid.uuid4(), "h": household_id, "event": event, "actor": actor_id, "proposers": list(proposers), "note": note, "at": at},
        )

    @staticmethod
    def _live_proposers(conn, household_id) -> list[uuid.UUID]:
        return [
            r.proposer_id
            for r in conn.execute(
                sa.text("SELECT proposer_id FROM proposals WHERE household_id = :h AND withdrawn_at IS NULL ORDER BY proposed_at, id"),
                {"h": household_id},
            )
        ]

    @staticmethod
    def _names(conn, ids) -> list[str]:
        names = {r.id: r.name for r in conn.execute(sa.text("SELECT id, name FROM users WHERE id = ANY(:ids)"), {"ids": list(ids)})}
        return [names.get(i, "") for i in ids]

    @staticmethod
    def _proposer_names(conn, household_id) -> list[dict]:
        return [
            {"id": str(r.id), "name": r.name, "note": r.note, "proposed_at": _iso(r.proposed_at), "how": r.how}
            for r in conn.execute(
                sa.text(
                    "SELECT u.id, u.name, pr.note, pr.proposed_at, pr.how FROM proposals pr JOIN users u ON u.id = pr.proposer_id"
                    " WHERE pr.household_id = :h AND pr.withdrawn_at IS NULL ORDER BY pr.proposed_at, pr.id"
                ),
                {"h": household_id},
            )
        ]

    def _flags(self, conn, household_id) -> dict:
        """What the acceptor should look at: several Proposed Households matched (merged into the oldest) and a Contact shared
        with an accepted Household. Never shown to a proposer."""
        several = conn.execute(
            sa.text("SELECT 1 FROM planning_history WHERE household_id = :h AND event = 'merged' AND note = :n LIMIT 1"),
            {"h": household_id, "n": SEVERAL_NOTE},
        ).first()
        status = conn.execute(sa.text("SELECT planning_status FROM households WHERE id = :h"), {"h": household_id}).scalar()
        shared = status == "proposed" and bool(self._shared_accepted(conn, household_id))
        return {"several_matches": several is not None, "shares_accepted_household": shared}

    @staticmethod
    def _lock_decidable(conn, household_id, reach: AcceptReach) -> None:
        """The Household the caller may decide for, locked: NotFound outside reach, 409 `not_proposed` once decided."""
        clause, params = reach.clause("h", decided=True)
        row = conn.execute(
            sa.text(f"SELECT h.planning_status FROM households h WHERE h.id = :id AND {clause} FOR UPDATE OF h"),
            {"id": household_id, **params},
        ).one_or_none()
        if row is None:
            raise NotFound
        if row.planning_status != "proposed":
            raise Conflict("not_proposed")

    @staticmethod
    def _household_view(conn, row, status: str, mine) -> dict:
        """The Household's fields with its Contacts and Guests: all of them, or only those `mine` (a proposer) added."""
        contacts = conn.execute(
            sa.text(
                "SELECT c.id, c.kind, c.value, c.apps, c.address_lines, c.city, c.postal_code, c.country, hc.added_by_proposer, u.name AS added_by_name"
                " FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id LEFT JOIN users u ON u.id = hc.added_by_proposer"
                " WHERE hc.household_id = :id AND hc.removed_at IS NULL AND (CAST(:mine AS uuid) IS NULL OR hc.added_by_proposer = :mine"
                " OR EXISTS (SELECT 1 FROM household_history sh WHERE sh.household_id = hc.household_id AND sh.contact_id = hc.contact_id"
                "  AND sh.action = 'contact_shared' AND sh.actor_id = :mine))"
                " ORDER BY array_position(ARRAY['phone', 'email', 'postal'], c.kind), c.value, hc.created_at, c.id"
            ),
            {"id": row.id, "mine": mine},
        ).all()
        guests = conn.execute(
            sa.text(
                "SELECT g.id, g.name, g.side, g.diet, g.food_needs, g.access_needs, g.staff_note, g.birth_date, g.stated_age,"
                " g.added_by_proposer, u.name AS added_by_name FROM guests g LEFT JOIN users u ON u.id = g.added_by_proposer"
                " WHERE g.household_id = :id AND g.removed_at IS NULL AND (CAST(:mine AS uuid) IS NULL OR g.added_by_proposer = :mine)"
                " ORDER BY lower(g.name), g.id"
            ),
            {"id": row.id, "mine": mine},
        ).all()
        shared = {}
        if mine is None:
            for r in conn.execute(
                sa.text(
                    "SELECT DISTINCT sh.contact_id, u.id, u.name FROM household_history sh JOIN users u ON u.id = sh.actor_id"
                    " WHERE sh.household_id = :id AND sh.action = 'contact_shared' ORDER BY u.name, u.id"
                ),
                {"id": row.id},
            ):
                shared.setdefault(r.contact_id, []).append(_person(r.id, r.name))
        return {
            "id": str(row.id), "name": row.name, "status": status, "default_side": row.default_side,
            "preferred_language": row.preferred_language, "preferred_channel": row.preferred_channel,
            "home_city": row.home_city, "home_location": _stored_location(row),
            "contacts": [
                {
                    "id": str(c.id), "kind": c.kind, "value": c.value, "apps": list(c.apps), "address_lines": c.address_lines,
                    "city": c.city, "postal_code": c.postal_code, "country": c.country,
                    "added_by": _person(c.added_by_proposer, c.added_by_name),
                    **({"also_given_by": shared[c.id]} if c.id in shared else {}),
                }
                for c in contacts
            ],
            "guests": [
                {
                    "id": str(g.id), "name": g.name, "side": g.side, "diet": g.diet, "food_needs": list(g.food_needs),
                    "access_needs": list(g.access_needs), "staff_note": g.staff_note,
                    "birth_date": g.birth_date.isoformat() if g.birth_date else None, "stated_age": g.stated_age,
                    "added_by": _person(g.added_by_proposer, g.added_by_name),
                }
                for g in guests
            ],
        }
