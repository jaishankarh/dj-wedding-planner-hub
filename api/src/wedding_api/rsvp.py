"""RSVP answers (Spec 4.3, #196, #200, #201): attendance per Guest per Ceremony, and each attending
Guest's Stay Window, Stay Need, Travel Need per Travel Leg and Transfer Needs. The only writer of them.

    read(conn, scope, now) -> {"answers": [...]} | None                what a Magic Link may see
    answer_attendance(conn, actor, household_id, answers)              in the caller's transaction
    answer_stay(conn, actor, household_id, guest_id, body)             in the caller's transaction
    answer_travel(conn, actor, household_id, guest_id, body)           in the caller's transaction
    answer_transfers(conn, actor, household_id, guest_id, body)        in the caller's transaction

    GET /api/link/rsvp               the answers in the link's Household, with who last changed each
    PUT /api/link/rsvp/attendance    {"answers": [{"guest_id", "ceremony_id", "answer"}]} (answer route)
    PUT /api/link/rsvp/guests/{guest_id}/stay
        {"window"?: {"arrival", "departure"}, "need"?: "host_arranged"|"self_arranged"|"not_needed"}
        (answer route; equal dates mean they arrive and leave the same day)
    PUT /api/link/rsvp/guests/{guest_id}/travel
        {"legs": [{"direction", "from", "to", "need"}]}  (answer route)
    PUT /api/link/rsvp/guests/{guest_id}/transfers
        {"transfers": [{"ceremony_id", "kind": "arrival"|"to_ceremony"|"from_ceremony"|"departure",
         "need": "needed"|"not_needed", "place"?, "city"?, "time"?: "HH:MM"}]}  (answer route; a needed
        ride gives all three, a not needed one none)

Rules:
- `answer` is `attending` or `not_attending`; no row means not yet answered;
- a Household Link and a Guest Link answer for any Guest of their own Household (ADR-022);
- all or nothing: a Guest outside the Household, or a Ceremony the resolver doesn't give that Guest,
  refuses the whole batch as `OutOfScope` (to a link: the same 404 as an unknown link);
- a Household that is removed or not accepted, a Guest Link whose Guest is removed or now a minor, or a
  link revoked meanwhile, is `OutOfScope` too; the Household's row is locked for the write;
- only a changed answer is written, with its provenance and one Household history entry; an unchanged
  one keeps who and when;
- a change to an answer the Super Admin has overridden refuses the batch (`override_lock.Overridden`);
  sending it unchanged is fine;
- an answer for a Ceremony the Guest is no longer invited to is kept but not shown;
- stay questions are open for a Guest attending a Ceremony that has a date (ADR-019), else
  `NotOpen`; a Stay Window covers every such Ceremony, else `MissesCeremony`;
- a stay Assistance Request is wanted while the Guest's Stay Need is Host-arranged and they attend
  a dated Ceremony;
- Travel Legs are derived on read (`travel_legs.py`) from the Household's home city and the dated
  Ceremonies the Guest attends. An answer whose leg is no longer derived is kept, hidden from a link
  and shown to staff as stale. A part of a leg a Gateway has split takes the whole leg's answer until
  it has its own. A leg's Assistance Request is wanted while it is derived and its answer is
  Host-arranged;
- Transfer Needs are asked per Ceremony with a date that the Guest attends; an answer for one they no
  longer attend is kept, hidden from a link and shown to staff as stale. A ride's Assistance Request
  is wanted while it is Needed and the Guest still attends that Ceremony;
- every kind of request is re-checked when a Guest's stay, travel or transfers are saved, and for every
  Guest named in an attendance save, changed or not; removing a Guest or Household withdraws theirs.
  Nothing else re-checks, so after a lost Invitation, a cleared date or a changed home city a request
  stands until that next save (Spec 6.2 must re-check);
- typed places are personal data: never logged, never in a URL, never in Household history;
- logs carry ids, the actor's kind and counts only.

Erasure (#213) must register an eraser for `attendance`, `stay_windows`, `stay_needs`,
`travel_needs`, `transfer_needs` and
`assistance_requests`.
"""

from __future__ import annotations

import json
import re
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from . import assistance, logs, override_lock, overrides
from .ceremonies import LISTED_SQL, PROGRAMME_ORDER, ceremony as listed_ceremony, name_sql
from .households import Households
from .invitations import invited_in_household
from .magic_links import GUEST, LinkNotFound, LinkScope, answer_scope, gated_scope, is_live_on
from .permissions import SUPER_ADMIN
from .travel_legs import DIRECTIONS, Leg, derive, gateways_for


ATTENDANCE = "attendance"  # the Override kind: target "<guest>:<ceremony>"
ANSWERS = ("attending", "not_attending")
MAX_ANSWERS = 500  # far above a full Household times every Ceremony
NEEDS = ("host_arranged", "self_arranged", "not_needed")
MAX_STAY_DAYS = 60  # a longer window is a typed year or month gone wrong
STAY, LEG, TRANSFER = "stay", "leg", "transfer"  # Assistance Request kinds
RIDES = ("arrival", "to_ceremony", "from_ceremony", "departure")  # Transfer Need kinds, in the day's order
RIDE_NEEDS = ("needed", "not_needed")
RIDE_DETAILS = ("place", "city", "time")
MAX_TRANSFERS = 200  # far above four rides for every Ceremony
MAX_RIDE_PLACE = 200
TIME_OF_DAY = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
MAX_LEGS = 50  # far above the legs of every Ceremony
MAX_PLACE = 120
HOUSEHOLD_LINK, GUEST_LINK, STAFF = "household_link", "guest_link", "staff"

logs.register_field("actor_kind", "enum")


@dataclass(frozen=True)
class Actor:
    """Who is answering: a Magic Link (`id` is the link's) or a staff User (`id` is theirs)."""

    kind: str  # HOUSEHOLD_LINK | GUEST_LINK | STAFF
    id: uuid.UUID
    how: str = "app"  # how the answer was heard: app; phone, in_person, message (staff, `households.HEARD_HOWS`)
    guest_id: uuid.UUID | None = None  # a Guest Link's own Guest
    role: str | None = None  # a staff User's Role (the override lock lets the Super Admin through)

    @classmethod
    def of_link(cls, scope: LinkScope) -> "Actor":
        return cls(GUEST_LINK if scope.kind == GUEST else HOUSEHOLD_LINK, scope.link_id, guest_id=scope.guest_id)


class Invalid(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class OutOfScope(Exception):
    pass


class NotOpen(Exception):
    """This Guest attends no dated Ceremony yet."""


class LegChanged(Exception):
    """A travel answer names a leg that is not (or no longer) one of the Guest's."""


class NotAsked(Exception):
    """A transfer answer names a Ceremony the Guest is not (or no longer) asked about."""


class MissesCeremony(Exception):
    """The Stay Window leaves out a dated Ceremony the Guest attends."""


def _parse(answers: Any) -> dict[tuple[uuid.UUID, uuid.UUID], str]:
    """{(Guest id, Ceremony id): answer}. Never echoes what was sent."""
    if not isinstance(answers, list) or not 0 < len(answers) <= MAX_ANSWERS:
        raise Invalid("invalid_body")
    out: dict[tuple[uuid.UUID, uuid.UUID], str] = {}
    for item in answers:
        if not isinstance(item, dict) or set(item) != {"guest_id", "ceremony_id", "answer"}:
            raise Invalid("invalid_body")
        try:
            pair = (uuid.UUID(item["guest_id"]), uuid.UUID(item["ceremony_id"]))
        except (ValueError, TypeError, AttributeError):
            raise Invalid("invalid_body") from None
        if item["answer"] not in ANSWERS:
            raise Invalid("unknown_answer")
        if pair in out:
            raise Invalid("duplicate_answer")
        out[pair] = item["answer"]
    return out


def answer_attendance(
    conn: sa.Connection, actor: Actor, household_id: uuid.UUID, answers: Any, now: datetime | None = None
) -> int:
    """Write these attendance answers for this Household, in the caller's transaction. Returns how many changed.
    The caller has already decided this actor may act for this Household."""
    wanted = _parse(answers)
    now = now or datetime.now(UTC)
    guests = _guests_for_write(conn, actor, household_id, now)
    invited = invited_in_household(conn, household_id)
    if any(guest not in guests or ceremony not in invited.get(guest, ()) for guest, ceremony in wanted):
        raise OutOfScope
    current = {
        (r.guest_id, r.ceremony_id): r.answer
        for r in conn.execute(
            sa.text("SELECT guest_id, ceremony_id, answer FROM attendance WHERE guest_id = ANY(:g)"), {"g": list(guests)}
        )
    }
    changed = {pair: answer for pair, answer in wanted.items() if current.get(pair) != answer}
    for guest, ceremony in changed:
        override_lock.check(conn, ATTENDANCE, f"{guest}:{ceremony}", actor)
    for (guest, ceremony), answer in changed.items():
        _write(conn, actor, household_id, guest, ceremony, current.get((guest, ceremony)), answer, now)
    # every Guest named, changed or not: a lost Invitation, date or home city is caught on this save
    _sync_requests(conn, household_id, {guest for guest, _ in wanted}, invited, now)
    if changed:
        who = {"by": actor.id} if actor.kind == STAFF else {}
        logs.event("attendance answered", household=household_id, actor_kind=actor.kind, count=len(changed), **who)
    return len(changed)


def _guests_for_write(conn, actor: Actor, household_id, now: datetime) -> set:
    """The Guests this actor may answer for now, with the Household's row locked; else `OutOfScope`."""
    guests = Households.link_guest_ids(conn, household_id, actor.guest_id, now, lock=True)
    if guests is None or (actor.kind != STAFF and not is_live_on(conn, actor.id)):
        raise OutOfScope
    return guests


def _guest_for_write(conn, actor: Actor, household_id, guest_id: str, now: datetime) -> uuid.UUID:
    """This Guest of the Household, for an actor who may answer for them now; else `OutOfScope`."""
    guests = _guests_for_write(conn, actor, household_id, now)
    try:
        guest = uuid.UUID(str(guest_id))
    except ValueError:
        raise OutOfScope from None
    if guest not in guests:
        raise OutOfScope
    return guest


def _write(conn, actor: Actor, household_id, guest_id, ceremony_id, old: str | None, new: str, now: datetime) -> None:
    staff = actor.kind == STAFF
    link_id, user_id = (None, actor.id) if staff else (actor.id, None)
    conn.execute(
        sa.text(
            "INSERT INTO attendance (guest_id, ceremony_id, answer, actor_kind, link_id, user_id, how, on_behalf, at)"
            " VALUES (:g, :c, :answer, :kind, :link, :user, :how, :behalf, :at)"
            " ON CONFLICT (guest_id, ceremony_id) DO UPDATE SET answer = EXCLUDED.answer, actor_kind = EXCLUDED.actor_kind,"
            " link_id = EXCLUDED.link_id, user_id = EXCLUDED.user_id, how = EXCLUDED.how,"
            " on_behalf = EXCLUDED.on_behalf, at = EXCLUDED.at"
        ),
        {"g": guest_id, "c": ceremony_id, "answer": new, "kind": actor.kind, "link": link_id, "user": user_id,
         "how": actor.how, "behalf": staff, "at": now},
    )
    names = conn.execute(
        sa.text(f"SELECT g.name AS guest, {name_sql(':c')} AS ceremony FROM guests g WHERE g.id = :g"),
        {"g": guest_id, "c": ceremony_id},
    ).one()
    Households._record(
        conn, household_id, user_id, actor.how, "attendance_answered",
        {"guest": [None, names.guest], "ceremony_id": [None, str(ceremony_id)], "ceremony": [None, names.ceremony],
         "attendance": [old, new]},
        now, guest_id=guest_id, link_id=link_id,
    )


# ---- Stay Window and Stay Need (#200) -------------------------------------------------------------


def _parse_stay(body: Any) -> tuple[tuple[date, date] | None, str | None]:
    """(window, need), at least one. Never echoes what was sent."""
    if not isinstance(body, dict) or not body or not set(body) <= {"window", "need"}:
        raise Invalid("invalid_body")
    window = need = None
    if "window" in body:
        given = body["window"]
        if not isinstance(given, dict) or set(given) != {"arrival", "departure"}:
            raise Invalid("invalid_body")
        try:
            window = (date.fromisoformat(given["arrival"]), date.fromisoformat(given["departure"]))
        except (ValueError, TypeError):
            raise Invalid("invalid_dates") from None
        if not 0 <= (window[1] - window[0]).days <= MAX_STAY_DAYS:
            raise Invalid("invalid_dates")
    if "need" in body:
        need = body["need"]
        if need not in NEEDS:
            raise Invalid("unknown_need")
    return window, need


def _attending(conn: sa.Connection, guests: set, invited: dict) -> dict[uuid.UUID, list[tuple[date, str, uuid.UUID]]]:
    """For each of these Guests attending a Ceremony they are still invited to: (date, city, id) of those
    that have a date, in programme order (empty while every one is Date to be announced)."""
    rows = conn.execute(
        sa.text(
            f"SELECT a.guest_id, a.ceremony_id, c.date, c.city FROM attendance a JOIN ({LISTED_SQL}) c ON c.id = a.ceremony_id"
            f" WHERE a.answer = 'attending' AND a.guest_id = ANY(:g){PROGRAMME_ORDER}"
        ),
        {"g": list(guests)},
    )
    found: dict[uuid.UUID, list[tuple[date, str, uuid.UUID]]] = {}
    for r in rows:
        if r.ceremony_id in invited.get(r.guest_id, ()):
            dated = found.setdefault(r.guest_id, [])
            if r.date is not None:
                dated.append((r.date, r.city, r.ceremony_id))
    return found


def _stay_rows(conn: sa.Connection, table: str, guests: set) -> dict:
    """The Guests' rows of `stay_windows` or `stay_needs`, with their authors' names."""
    rows = conn.execute(
        sa.text(
            f"SELECT s.*, u.name AS user_name, lg.name AS link_guest FROM {table} s LEFT JOIN users u ON u.id = s.user_id"
            " LEFT JOIN magic_links ml ON ml.id = s.link_id LEFT JOIN guests lg ON lg.id = ml.guest_id"
            " WHERE s.guest_id = ANY(:g)"
        ),
        {"g": list(guests)},
    )
    return {r.guest_id: r for r in rows}


def _sync_requests(conn: sa.Connection, household_id: uuid.UUID, guests: set, invited: dict, now: datetime) -> None:
    """Make these Guests' stay, leg and transfer Assistance Requests match their answers and where they
    now go."""
    if not guests:
        return
    attending = _attending(conn, guests, invited)
    for guest, row in _stay_rows(conn, "stay_needs", guests).items():
        wanted = row.need == "host_arranged" and bool(attending.get(guest))
        assistance.sync(conn, STAY, guest, wanted, row._mapping, now)
    rows = _travel_rows(conn, guests)
    states = assistance.states(conn, LEG, guests)
    journeys = _journeys(conn, household_id, attending)
    for guest in guests:
        wanted = {}
        for leg in journeys.get(guest, []):
            row, _ = _answer_of(rows.get(guest, {}), leg)
            if row is not None and row.need == "host_arranged":
                wanted[_source(leg.key)] = row._mapping
        asked = {source for (g, source), state in states.items() if g == guest and state == assistance.REQUESTED}
        for source in sorted(asked | set(wanted)):
            assistance.sync(conn, LEG, guest, source in wanted, wanted.get(source, {}), now, source)
    rides = _transfer_rows(conn, guests)
    states = assistance.states(conn, TRANSFER, guests)
    for guest in guests:
        dated = {ceremony for _, _, ceremony in attending.get(guest, [])}
        wanted = {
            _ride_source(*key): row._mapping
            for key, row in rides.get(guest, {}).items() if row.need == "needed" and key[0] in dated
        }
        asked = {source for (g, source), state in states.items() if g == guest and state == assistance.REQUESTED}
        for source in sorted(asked | set(wanted)):
            assistance.sync(conn, TRANSFER, guest, source in wanted, wanted.get(source, {}), now, source)


def _misses(arrival: date, departure: date, dates: list[date]) -> bool:
    return arrival > min(dates) or departure < max(dates)


def answer_stay(
    conn: sa.Connection, actor: Actor, household_id: uuid.UUID, guest_id: str, body: Any, now: datetime | None = None
) -> None:
    """Write a Guest's Stay Window, Stay Need or both, in the caller's transaction. The caller has
    already decided this actor may act for this Household."""
    window, need = _parse_stay(body)
    now = now or datetime.now(UTC)
    guest = _guest_for_write(conn, actor, household_id, guest_id, now)
    invited = invited_in_household(conn, household_id)
    dates = [day for day, _, _ in _attending(conn, {guest}, invited).get(guest, [])]
    if not dates:
        raise NotOpen
    if window and _misses(*window, dates):
        raise MissesCeremony
    changes: dict = {}
    if window:
        before = _stay_rows(conn, "stay_windows", {guest}).get(guest)
        old = (before.arrival_date, before.departure_date) if before else (None, None)
        if old != window:
            _put_stay(conn, "stay_windows", actor, guest, {"arrival_date": window[0], "departure_date": window[1]}, now)
            changes["arrival"] = [old[0] and old[0].isoformat(), window[0].isoformat()]
            changes["departure"] = [old[1] and old[1].isoformat(), window[1].isoformat()]
    if need:
        before = _stay_rows(conn, "stay_needs", {guest}).get(guest)
        old_need = before.need if before else None
        if old_need != need:
            _put_stay(conn, "stay_needs", actor, guest, {"need": need}, now)
            changes["stay_need"] = [old_need, need]
    _sync_requests(conn, household_id, {guest}, invited, now)
    if changes:
        name = conn.execute(sa.text("SELECT name FROM guests WHERE id = :g"), {"g": guest}).scalar_one()
        user_id, link_id = (actor.id, None) if actor.kind == STAFF else (None, actor.id)
        Households._record(
            conn, household_id, user_id, actor.how, "stay_answered", {"guest": [None, name], **changes},
            now, guest_id=guest, link_id=link_id,
        )
        who = {"by": actor.id} if actor.kind == STAFF else {}
        logs.event("stay answered", household=household_id, actor_kind=actor.kind, **who)


def _put_stay(conn, table: str, actor: Actor, guest_id, values: dict, now: datetime) -> None:
    staff = actor.kind == STAFF
    row = {
        "guest_id": guest_id, **values, "actor_kind": actor.kind, "link_id": None if staff else actor.id,
        "user_id": actor.id if staff else None, "how": actor.how, "on_behalf": staff, "at": now,
    }
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in row if c != "guest_id")
    conn.execute(
        sa.text(
            f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join(':' + c for c in row)})"
            f" ON CONFLICT (guest_id) DO UPDATE SET {updates}"
        ),
        row,
    )


def _given(row, staff: bool) -> dict:
    """Who gave a stay answer and when, in the shape of an attendance answer's."""
    by = {"kind": row.actor_kind}
    name = row.user_name if row.actor_kind == STAFF else row.link_guest
    if name:
        by["name"] = name
    out = {"by": by, "at": row.at.astimezone(UTC).isoformat(), "on_behalf": row.on_behalf}
    if staff:
        out["how"] = row.how
    return out


def stays_of(conn: sa.Connection, guests: set, invited: dict, staff: bool = False) -> list[dict]:
    """The stay questions of these Guests, by name. A link gets the attending ones; `staff` also gets a
    Guest no longer attending who has an answer or a request, and how each answer was heard."""
    attending = _attending(conn, guests, invited)
    windows = _stay_rows(conn, "stay_windows", guests)
    needs = _stay_rows(conn, "stay_needs", guests)
    requests = assistance.states(conn, STAY, guests)
    shown = set(attending)
    if staff:
        shown |= set(windows) | set(needs) | {guest for guest, _ in requests}
    ordered = conn.execute(
        sa.text("SELECT id FROM guests WHERE id = ANY(:g) ORDER BY lower(name), id"), {"g": list(shown)}
    ).scalars()
    out = []
    for guest in ordered:
        dates = [day for day, _, _ in attending.get(guest, [])]
        window, need = windows.get(guest), needs.get(guest)
        out.append({
            "guest_id": str(guest),
            "open": bool(dates),
            "first_date": min(dates).isoformat() if dates else None,
            "last_date": max(dates).isoformat() if dates else None,
            "window": {"arrival": window.arrival_date.isoformat(), "departure": window.departure_date.isoformat(),
                       **_given(window, staff)} if window else None,
            "need": {"value": need.need, **_given(need, staff)} if need else None,
            "request": requests.get((guest, "")),
            # A stored window is not re-checked when attendance or a date changes: said, never blocked.
            "misses_ceremony": bool(window and dates and _misses(window.arrival_date, window.departure_date, dates)),
        })
    return out


# ---- Travel Need per Travel Leg (#201) ------------------------------------------------------------


def _parse_travel(body: Any) -> dict[tuple[str, str, str], str]:
    """{leg key: need}. Never echoes what was sent."""
    legs = body.get("legs") if isinstance(body, dict) and set(body) == {"legs"} else None
    if not isinstance(legs, list) or not 0 < len(legs) <= MAX_LEGS:
        raise Invalid("invalid_body")
    out: dict[tuple[str, str, str], str] = {}
    for item in legs:
        if not isinstance(item, dict) or set(item) != {"direction", "from", "to", "need"}:
            raise Invalid("invalid_body")
        places = (item["from"], item["to"])
        if item["direction"] not in DIRECTIONS or not all(isinstance(p, str) and 0 < len(p) <= MAX_PLACE for p in places):
            raise Invalid("invalid_body")
        if item["need"] not in NEEDS:
            raise Invalid("unknown_need")
        key = Leg(item["direction"], *places).key
        if key in out:
            raise Invalid("duplicate_answer")
        out[key] = item["need"]
    return out


def _source(key: tuple[str, str, str]) -> str:
    """A leg's identity as an Assistance Request's `source`."""
    return json.dumps(key, ensure_ascii=False)


def _journeys(conn: sa.Connection, household_id: uuid.UUID, attending: dict) -> dict[uuid.UUID, list[Leg]]:
    home = Households.home_city(conn, household_id)
    return {
        guest: derive(home, [city for _, city, _ in dated], lambda city: gateways_for(conn, city))
        for guest, dated in attending.items()
    }


def _travel_rows(conn: sa.Connection, guests: set) -> dict[uuid.UUID, dict]:
    """{Guest id: {leg key: row}} of `travel_needs`, with their authors' names."""
    rows = conn.execute(
        sa.text(
            "SELECT s.*, u.name AS user_name, lg.name AS link_guest FROM travel_needs s LEFT JOIN users u ON u.id = s.user_id"
            " LEFT JOIN magic_links ml ON ml.id = s.link_id LEFT JOIN guests lg ON lg.id = ml.guest_id"
            " WHERE s.guest_id = ANY(:g) ORDER BY s.at, s.direction, s.from_key, s.to_key"
        ),
        {"g": list(guests)},
    )
    found: dict[uuid.UUID, dict] = {}
    for r in rows:
        found.setdefault(r.guest_id, {})[(r.direction, r.from_key, r.to_key)] = r
    return found


def _answer_of(rows: dict, leg: Leg):
    """(the row answering this leg or None, whether it is the whole leg's, taken by a part of it)."""
    own = rows.get(leg.key)
    if own is not None or leg.whole is None:
        return own, False
    whole = rows.get(leg.whole_key)
    return whole, whole is not None


def answer_travel(
    conn: sa.Connection, actor: Actor, household_id: uuid.UUID, guest_id: str, body: Any, now: datetime | None = None
) -> None:
    """Write a Guest's Travel Need for some of their legs, all or nothing, in the caller's transaction.
    The caller has already decided this actor may act for this Household."""
    wanted = _parse_travel(body)
    now = now or datetime.now(UTC)
    guest = _guest_for_write(conn, actor, household_id, guest_id, now)
    invited = invited_in_household(conn, household_id)
    attending = _attending(conn, {guest}, invited)
    if not attending.get(guest):
        raise NotOpen
    legs = {leg.key: leg for leg in _journeys(conn, household_id, attending)[guest]}
    if not set(wanted) <= set(legs):
        raise LegChanged
    rows = _travel_rows(conn, {guest}).get(guest, {})
    name = conn.execute(sa.text("SELECT name FROM guests WHERE id = :g"), {"g": guest}).scalar_one()
    user_id, link_id = (actor.id, None) if actor.kind == STAFF else (None, actor.id)
    changed = 0
    for key, leg in legs.items():  # in journey order
        if key not in wanted:
            continue
        before, _ = _answer_of(rows, leg)
        old = before.need if before else None
        if old == wanted[key]:
            continue
        _put_travel(conn, actor, guest, leg, wanted[key], now)
        Households._record(
            conn, household_id, user_id, actor.how, "travel_answered",
            {"guest": [None, name], "travel_leg": [None, f"{leg.origin} to {leg.destination}"], "travel_need": [old, wanted[key]]},
            now, guest_id=guest, link_id=link_id,
        )
        changed += 1
    _sync_requests(conn, household_id, {guest}, invited, now)
    if changed:
        who = {"by": actor.id} if actor.kind == STAFF else {}
        logs.event("travel answered", household=household_id, actor_kind=actor.kind, count=changed, **who)


def _put_travel(conn, actor: Actor, guest_id, leg: Leg, need: str, now: datetime) -> None:
    staff = actor.kind == STAFF
    direction, from_key, to_key = leg.key
    conn.execute(
        sa.text(
            "INSERT INTO travel_needs (guest_id, direction, from_key, to_key, from_place, to_place, need, actor_kind,"
            " link_id, user_id, how, on_behalf, at) VALUES (:g, :direction, :from_key, :to_key, :origin, :destination,"
            " :need, :kind, :link, :user, :how, :behalf, :at) ON CONFLICT (guest_id, direction, from_key, to_key)"
            " DO UPDATE SET from_place = EXCLUDED.from_place, to_place = EXCLUDED.to_place, need = EXCLUDED.need,"
            " actor_kind = EXCLUDED.actor_kind, link_id = EXCLUDED.link_id, user_id = EXCLUDED.user_id,"
            " how = EXCLUDED.how, on_behalf = EXCLUDED.on_behalf, at = EXCLUDED.at"
        ),
        {"g": guest_id, "direction": direction, "from_key": from_key, "to_key": to_key, "origin": leg.origin,
         "destination": leg.destination, "need": need, "kind": actor.kind, "link": None if staff else actor.id,
         "user": actor.id if staff else None, "how": actor.how, "behalf": staff, "at": now},
    )


def _leg_shown(leg: Leg, rows: dict, states: dict, guest: uuid.UUID, staff: bool) -> dict:
    row, inherited = _answer_of(rows, leg)
    request = states.get((guest, _source(leg.key)))
    if request is None and inherited:  # not saved since the split: the whole leg's request still stands
        request = states.get((guest, _source(leg.whole_key)))
    return {
        "direction": leg.direction, "from": leg.origin, "to": leg.destination,
        "need": {"value": row.need, **_given(row, staff)} if row else None,
        "request": request,
        "split_from": {"from": leg.whole[0], "to": leg.whole[1]} if inherited else None,
    }


def travel_of(conn: sa.Connection, household_id: uuid.UUID, guests: set, invited: dict, staff: bool = False) -> list[dict]:
    """The travel questions of these Guests, by name. A link gets the attending ones and only the legs
    now derived; `staff` also gets the `stale` answers, and so a Guest no longer attending who has one."""
    attending = _attending(conn, guests, invited)
    journeys = _journeys(conn, household_id, attending)
    rows = _travel_rows(conn, guests)
    states = assistance.states(conn, LEG, guests)
    home_known = bool((Households.home_city(conn, household_id) or "").strip())
    ordered = conn.execute(
        sa.text("SELECT id FROM guests WHERE id = ANY(:g) ORDER BY lower(name), id"),
        {"g": list(set(attending) | (set(rows) if staff else set()))},
    ).scalars()
    out = []
    for guest in ordered:
        legs = journeys.get(guest, [])
        mine = rows.get(guest, {})
        entry = {
            "guest_id": str(guest), "open": bool(attending.get(guest)), "home_known": home_known,
            "legs": [_leg_shown(leg, mine, states, guest, staff) for leg in legs],
        }
        if staff:
            current = {leg.key for leg in legs} | {leg.whole_key for leg in legs}
            entry["stale"] = [
                {"direction": row.direction, "from": row.from_place, "to": row.to_place,
                 "need": {"value": row.need, **_given(row, staff)}, "request": states.get((guest, _source(key)))}
                for key, row in mine.items() if key not in current
            ]
        out.append(entry)
    return out


# ---- Transfer Needs (#202) ------------------------------------------------------------------------


def _ride_detail(item: dict, name: str, limit: int) -> str:
    value = item.get(name)
    if value is None:
        raise Invalid(f"{name}_required")
    if not isinstance(value, str) or "\x00" in value:
        raise Invalid("invalid_body")
    value = value.strip()
    if not value:
        raise Invalid(f"{name}_required")
    if len(value) > limit:
        raise Invalid(f"{name}_too_long")
    return value


def _parse_transfers(body: Any) -> dict[tuple[uuid.UUID, str], dict]:
    """{(Ceremony id, kind): {need, place, city, time}}. Never echoes what was sent."""
    items = body.get("transfers") if isinstance(body, dict) and set(body) == {"transfers"} else None
    if not isinstance(items, list) or not 0 < len(items) <= MAX_TRANSFERS:
        raise Invalid("invalid_body")
    out: dict[tuple[uuid.UUID, str], dict] = {}
    for item in items:
        if not isinstance(item, dict) or not {"ceremony_id", "kind", "need"} <= set(item):
            raise Invalid("invalid_body")
        try:
            ceremony = uuid.UUID(item["ceremony_id"])
        except (ValueError, TypeError, AttributeError):
            raise Invalid("invalid_body") from None
        kind, need = item["kind"], item["need"]
        if kind not in RIDES:
            raise Invalid("unknown_kind")
        if need not in RIDE_NEEDS:
            raise Invalid("unknown_need")
        allowed = {"ceremony_id", "kind", "need", *(RIDE_DETAILS if need == "needed" else ())}
        if not set(item) <= allowed:
            raise Invalid("invalid_body")
        answer = {"need": need, "place": None, "city": None, "time": None}
        if need == "needed":
            answer["place"] = _ride_detail(item, "place", MAX_RIDE_PLACE)
            answer["city"] = _ride_detail(item, "city", MAX_PLACE)
            answer["time"] = _ride_detail(item, "time", sys.maxsize)  # its shape is checked next
            if not TIME_OF_DAY.fullmatch(answer["time"]):
                raise Invalid("invalid_time")
        if (ceremony, kind) in out:
            raise Invalid("duplicate_answer")
        out[(ceremony, kind)] = answer
    return out


def _ride_source(ceremony_id: uuid.UUID, kind: str) -> str:
    """A ride's identity as an Assistance Request's `source`."""
    return f"{ceremony_id}:{kind}"


def _transfer_rows(conn: sa.Connection, guests: set) -> dict[uuid.UUID, dict]:
    """{Guest id: {(Ceremony id, kind): row}} of `transfer_needs`, with their authors' names."""
    rows = conn.execute(
        sa.text(
            "SELECT s.*, u.name AS user_name, lg.name AS link_guest FROM transfer_needs s LEFT JOIN users u ON u.id = s.user_id"
            " LEFT JOIN magic_links ml ON ml.id = s.link_id LEFT JOIN guests lg ON lg.id = ml.guest_id"
            " WHERE s.guest_id = ANY(:g) ORDER BY s.at, s.ceremony_id, s.kind"
        ),
        {"g": list(guests)},
    )
    found: dict[uuid.UUID, dict] = {}
    for r in rows:
        found.setdefault(r.guest_id, {})[(r.ceremony_id, r.kind)] = r
    return found


def answer_transfers(
    conn: sa.Connection, actor: Actor, household_id: uuid.UUID, guest_id: str, body: Any, now: datetime | None = None
) -> None:
    """Write some of a Guest's Transfer Needs, all or nothing, in the caller's transaction. The caller
    has already decided this actor may act for this Household."""
    wanted = _parse_transfers(body)
    now = now or datetime.now(UTC)
    guest = _guest_for_write(conn, actor, household_id, guest_id, now)
    invited = invited_in_household(conn, household_id)
    dated = {ceremony for _, _, ceremony in _attending(conn, {guest}, invited).get(guest, [])}
    if not {ceremony for ceremony, _ in wanted} <= dated:
        raise NotAsked
    rows = _transfer_rows(conn, {guest}).get(guest, {})
    name = conn.execute(sa.text("SELECT name FROM guests WHERE id = :g"), {"g": guest}).scalar_one()
    user_id, link_id = (actor.id, None) if actor.kind == STAFF else (None, actor.id)
    changed = 0
    for (ceremony, kind), answer in wanted.items():
        before = rows.get((ceremony, kind))
        old = {"need": before.need, "place": before.place, "city": before.city, "time": before.pickup_time} if before else None
        if old == answer:
            continue
        _put_transfer(conn, actor, guest, ceremony, kind, answer, now)
        ceremony_name = conn.execute(sa.text(f"SELECT {name_sql(':c')}"), {"c": ceremony}).scalar()
        # The typed place and time stay out of history: more people read history than may see them.
        change = (
            {"transfer_need": [old and old["need"], answer["need"]]}
            if old is None or old["need"] != answer["need"] else {"transfer_details": [None, "changed"]}
        )
        Households._record(
            conn, household_id, user_id, actor.how, "transfer_answered",
            {"guest": [None, name], "ceremony": [None, ceremony_name], "transfer": [None, kind], **change},
            now, guest_id=guest, link_id=link_id,
        )
        changed += 1
    _sync_requests(conn, household_id, {guest}, invited, now)
    if changed:
        who = {"by": actor.id} if actor.kind == STAFF else {}
        logs.event("transfer answered", household=household_id, actor_kind=actor.kind, count=changed, **who)


def _put_transfer(conn, actor: Actor, guest_id, ceremony_id, kind: str, answer: dict, now: datetime) -> None:
    staff = actor.kind == STAFF
    row = {
        "guest_id": guest_id, "ceremony_id": ceremony_id, "kind": kind, "need": answer["need"], "place": answer["place"],
        "city": answer["city"], "pickup_time": answer["time"], "actor_kind": actor.kind,
        "link_id": None if staff else actor.id, "user_id": actor.id if staff else None, "how": actor.how,
        "on_behalf": staff, "at": now,
    }
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in row if c not in ("guest_id", "ceremony_id", "kind"))
    conn.execute(
        sa.text(
            f"INSERT INTO transfer_needs ({', '.join(row)}) VALUES ({', '.join(':' + c for c in row)})"
            f" ON CONFLICT (guest_id, ceremony_id, kind) DO UPDATE SET {updates}"
        ),
        row,
    )


def _ride_need(row, staff: bool) -> dict | None:
    if row is None:
        return None
    return {"value": row.need, "place": row.place, "city": row.city, "time": row.pickup_time, **_given(row, staff)}


def transfers_of(conn: sa.Connection, guests: set, invited: dict, staff: bool = False) -> list[dict]:
    """The transfer questions of these Guests, by name: the four rides of each dated Ceremony they
    attend, in programme order. `staff` also gets each Ceremony's name and the `stale` answers, and so
    a Guest no longer attending who has one."""
    attending = _attending(conn, guests, invited)
    rows = _transfer_rows(conn, guests)
    states = assistance.states(conn, TRANSFER, guests)
    names = {}
    if staff:
        listed = {ceremony for mine in rows.values() for ceremony, _ in mine}
        listed |= {ceremony for dated in attending.values() for _, _, ceremony in dated}
        names = dict(conn.execute(sa.text(f"SELECT c.id, c.name FROM ({LISTED_SQL}) c WHERE c.id = ANY(:ids)"), {"ids": list(listed)}).all())
    ordered = conn.execute(
        sa.text("SELECT id FROM guests WHERE id = ANY(:g) ORDER BY lower(name), id"),
        {"g": list(set(attending) | (set(rows) if staff else set()))},
    ).scalars()

    def shown(guest, ceremony, kind, row) -> dict:
        out = {
            "ceremony_id": str(ceremony), "kind": kind, "need": _ride_need(row, staff),
            "request": states.get((guest, _ride_source(ceremony, kind))),
        }
        if staff:
            out["ceremony"] = names.get(ceremony)
        return out

    out = []
    for guest in ordered:
        mine = rows.get(guest, {})
        dated = attending.get(guest, [])
        entry = {
            "guest_id": str(guest), "open": bool(dated),
            "rides": [
                {**shown(guest, ceremony, kind, mine.get((ceremony, kind))), "city": city}
                for _, city, ceremony in dated for kind in RIDES
            ],
        }
        if staff:
            asked = {ceremony for _, _, ceremony in dated}
            entry["stale"] = [shown(guest, *key, row) for key, row in mine.items() if key[0] not in asked]
        out.append(entry)
    return out


def read(conn: sa.Connection, scope: LinkScope, now: datetime) -> dict | None:
    """The answers this link may see, in Guest then programme order; None when there is nothing left to show."""
    guests = Households.link_guest_ids(conn, scope.household_id, scope.guest_id, now)
    if guests is None:
        return None
    invited = invited_in_household(conn, scope.household_id)
    return {
        "answers": answers_of(conn, guests, invited),
        "stays": stays_of(conn, guests, invited),
        "travel": travel_of(conn, scope.household_id, guests, invited),
        "transfers": transfers_of(conn, guests, invited),
    }


def answers_of(conn: sa.Connection, guests: set, invited: dict, staff: bool = False) -> list[dict]:
    """The answers of these Guests to the Ceremonies `invited` still gives them. `staff` adds how each
    was heard and, where the Super Admin has overridden it, since when."""
    rows = conn.execute(
        sa.text(
            "SELECT a.guest_id, a.ceremony_id, a.answer, a.actor_kind, a.on_behalf, a.how, a.at, u.name AS user_name, lg.name AS link_guest"
            f" FROM attendance a JOIN ({LISTED_SQL}) c ON c.id = a.ceremony_id JOIN guests g ON g.id = a.guest_id"
            " LEFT JOIN users u ON u.id = a.user_id"
            " LEFT JOIN magic_links ml ON ml.id = a.link_id LEFT JOIN guests lg ON lg.id = ml.guest_id"
            f" WHERE a.guest_id = ANY(:g){PROGRAMME_ORDER}, lower(g.name), g.id"
        ),
        {"g": list(guests)},
    ).all()
    rows = [r for r in rows if r.ceremony_id in invited.get(r.guest_id, ())]
    locked = override_lock.status(conn, ATTENDANCE, [f"{r.guest_id}:{r.ceremony_id}" for r in rows])
    out = []
    for r in rows:
        by = {"kind": r.actor_kind}
        name = r.user_name if r.actor_kind == STAFF else r.link_guest
        if name:
            by["name"] = name
        out.append({
            "guest_id": str(r.guest_id), "ceremony_id": str(r.ceremony_id), "answer": r.answer, "by": by,
            "at": r.at.astimezone(UTC).isoformat(), "on_behalf": r.on_behalf,
            "overridden": f"{r.guest_id}:{r.ceremony_id}" in locked,
        })
        if staff:
            out[-1]["how"] = r.how
            out[-1]["override"] = locked.get(f"{r.guest_id}:{r.ceremony_id}")
    return out


def rsvp_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()

    @router.get("/api/link/rsvp")
    def the_answers(scope: LinkScope = Depends(gated_scope)):
        with engine.connect() as conn:
            found = read(conn, scope, clock())
        if found is None:
            raise LinkNotFound
        return found

    @router.put("/api/link/rsvp/attendance")
    def answer(body: Any = Body(None), scope: LinkScope = Depends(answer_scope)):
        answers = body.get("answers") if isinstance(body, dict) and set(body) == {"answers"} else None
        try:
            with engine.begin() as conn:
                answer_attendance(conn, Actor.of_link(scope), scope.household_id, answers, clock())
                return read(conn, scope, clock())
        except Invalid as error:
            return JSONResponse({"error": error.code}, status_code=422)
        except OutOfScope:
            raise LinkNotFound from None
        except override_lock.Overridden:
            return JSONResponse(override_lock.OVERRIDDEN_BODY, status_code=409)

    @router.put("/api/link/rsvp/guests/{guest_id}/stay")
    def answer_one_stay(guest_id: str, body: Any = Body(None), scope: LinkScope = Depends(answer_scope)):
        try:
            with engine.begin() as conn:
                answer_stay(conn, Actor.of_link(scope), scope.household_id, guest_id, body, clock())
                return read(conn, scope, clock())
        except Invalid as error:
            return JSONResponse({"error": error.code}, status_code=422)
        except MissesCeremony:
            return JSONResponse({"error": "stay_window_misses_ceremony"}, status_code=422)
        except NotOpen:
            return JSONResponse({"error": "stay_not_open"}, status_code=409)
        except OutOfScope:
            raise LinkNotFound from None

    @router.put("/api/link/rsvp/guests/{guest_id}/travel")
    def answer_one_journey(guest_id: str, body: Any = Body(None), scope: LinkScope = Depends(answer_scope)):
        try:
            with engine.begin() as conn:
                answer_travel(conn, Actor.of_link(scope), scope.household_id, guest_id, body, clock())
                return read(conn, scope, clock())
        except Invalid as error:
            return JSONResponse({"error": error.code}, status_code=422)
        except NotOpen:
            return JSONResponse({"error": "travel_not_open"}, status_code=409)
        except LegChanged:
            return JSONResponse({"error": "travel_leg_changed"}, status_code=409)
        except OutOfScope:
            raise LinkNotFound from None

    @router.put("/api/link/rsvp/guests/{guest_id}/transfers")
    def answer_one_guests_rides(guest_id: str, body: Any = Body(None), scope: LinkScope = Depends(answer_scope)):
        try:
            with engine.begin() as conn:
                answer_transfers(conn, Actor.of_link(scope), scope.household_id, guest_id, body, clock())
                return read(conn, scope, clock())
        except Invalid as error:
            return JSONResponse({"error": error.code}, status_code=422)
        except NotAsked:
            return JSONResponse({"error": "transfer_not_open"}, status_code=409)
        except OutOfScope:
            raise LinkNotFound from None

    return router


# ---- Super Admin Override: one kind in Spec 1.2's registry ---------------------------------------


def _target(conn: sa.Connection, target: str):
    """(Guest id, Ceremony id, Household id, Guest name, Ceremony name) for a live Guest and a listed Ceremony."""
    first, _, second = str(target).partition(":")
    try:
        guest_id, ceremony_id = uuid.UUID(first), uuid.UUID(second)
    except ValueError:
        return None
    guest = conn.execute(
        sa.text(
            "SELECT g.name, g.household_id FROM guests g JOIN households h ON h.id = g.household_id"
            " AND h.removed_at IS NULL AND h.planning_status = 'accepted' WHERE g.id = :g AND g.removed_at IS NULL"
        ),
        {"g": guest_id},
    ).one_or_none()
    found = listed_ceremony(conn, ceremony_id)
    return (guest_id, ceremony_id, guest.household_id, guest.name, found["name"]) if guest and found else None


def _describe(conn: sa.Connection, target: str) -> str | None:
    found = _target(conn, target)
    return f"{found[3]} · {found[4]}" if found else None


def _read_answer(conn: sa.Connection, target: str) -> dict:
    found = _target(conn, target)
    answer = None
    if found:
        answer = conn.execute(
            sa.text("SELECT answer FROM attendance WHERE guest_id = :g AND ceremony_id = :c"), {"g": found[0], "c": found[1]}
        ).scalar()
    return {"answer": answer}


def _validate(value) -> dict:
    if not isinstance(value, dict) or set(value) != {"answer"} or value["answer"] not in ANSWERS:
        raise overrides.OverrideError("invalid_value")
    return {"answer": value["answer"]}


def _apply(conn, target, value, by) -> None:
    guest_id, ceremony_id, household_id, _, _ = _target(conn, target)
    actor = Actor(STAFF, by.id, role=SUPER_ADMIN)
    try:
        answer_attendance(
            conn, actor, household_id,
            [{"guest_id": str(guest_id), "ceremony_id": str(ceremony_id), "answer": value["answer"]}],
        )
    except OutOfScope:
        raise overrides.OverrideError("not_invited", 409) from None


def _show(value) -> str:
    return {"attending": "Attending", "not_attending": "Not attending"}.get((value or {}).get("answer"), "Not yet answered")


def _contract_target(conn) -> str:
    from .seed_ceremonies import ceremony_id
    from .seed_data import build_cast

    return f"{build_cast().households[0].guests[0].id}:{ceremony_id('reception')}"  # no seeded answer


def _contract_call(conn, target) -> tuple[str, dict]:
    guest, ceremony = target.split(":")
    return "/api/link/rsvp/attendance", {"answers": [{"guest_id": guest, "ceremony_id": ceremony, "answer": "not_attending"}]}


overrides.register(overrides.Kind(
    name=ATTENDANCE, label="Attendance", target_label="Guest and Ceremony",
    describe=_describe, read=_read_answer, validate=_validate, apply=_apply, show=_show,
    contract_target=_contract_target,
    write_routes=(
        overrides.WriteRoute(
            "PUT", "/api/link/rsvp/attendance", {"answer": "attending"}, _contract_call,
            link_household=lambda conn, target: _target(conn, target)[2],
        ),
    ),
))
