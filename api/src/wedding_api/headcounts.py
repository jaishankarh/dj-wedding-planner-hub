"""The Headcount module (Spec 6c.1; ADR-018, ADR-023): Headcount Items and their Proposed Headcount.

    items(conn, ceremony_id)                          a Ceremony's Items, oldest first
    add_item(conn, ceremony_id, body, by, now)        {name, kind, include_infants?}
    edit_item(conn, item_id, body)                    {name?, include_infants?}; the Kind never changes
    remove_item(conn, item_id, by, now)               marked removed, never deleted
    proposal(conn, item_id, today)                    the Proposed Headcount of one Item
    proposal_and_question(conn, item_id, today)       the same, and what to ask the AI estimator
    ai_fallback(conn), change_ai_fallback(conn, on, by)  the Super Admin's fallback switch

    invitees(conn, ceremony_id, today)                who is counted: one `Invitee` per invited Guest
    baseline(invitees, rates, city)                   each unanswered Guest's chance of coming, pure
    tally(invitees, kind, include_infants, city, rates)  the counting rules, a pure function over them
    rates(conn), change_rates(conn, body, by)         the baseline's rates (changes go in the settings history)

The counting rules (`today` only dates Age Groups while no Ceremony is dated):
- who: the Invitation resolver's Guests (so not Excluded, removed, or of a Household that is removed or
  not accepted: Proposed and erased Households never count);
- **Confirmed** is attending; **Maximum** is everyone invited who hasn't answered Not attending;
- a Diet not answered counts as Veg; a Guest counts under each of their Food Needs;
- Meals count plates: Adults and Teens an adult plate, Children a child plate, Infants none (they are
  left out of every number and split, and shown as `plates.infant`);
- the other Kinds count people, leaving Infants out unless the Item includes them;
- **Expected** is Confirmed plus the unanswered Guests' chances (the rules baseline, ADR-018), rounded
  up; each split and plate is rounded up on its own, and `explanation` says where the chances came from;
- `ai` is null here: the route fills it from the estimator (`headcount_ai.py` builds what it is sent,
  ADR-018), so a model is never called inside a database connection.

The baseline, for each unanswered Guest, takes the first rule that fits: their Household answered
attending another Ceremony (`answered_elsewhere`); else its home city is the Ceremony's city,
case-insensitive (`local_silent`); else `out_of_town_silent`. Once TURNOUT_MIN Households of the same
Side and in the Proposer's Circle have answered for this Ceremony (every invited Guest answered), the
rate is averaged with the share of their Guests attending.

Health Notes are never read here (ADR-023): this module doesn't import `health_notes`, and Spec 2.4's
exposure guard walks its routes.

Errors are `HeadcountError(code, status)`; an unknown or removed Item or Ceremony is `not_found`.
Nothing here logs: the routes log ids and counts only (ADR-021).
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields as dataclass_fields
from datetime import date, datetime, timedelta
from fractions import Fraction

import sqlalchemy as sa

from . import ceremonies, planning_settings
from .access import Reach
from .age_groups import age_group, first_ceremony_date
from .households import DIETS, FOOD_NEEDS
from .invitations import invited_guests
from .rsvp import answers_elsewhere, answers_for

KINDS = ("meals", "seats", "return_gifts", "other")
NAME_MAX = 80
SIDES = ("bride", "groom")
RULES = ("answered_elsewhere", "local_silent", "out_of_town_silent")  # in the order they are tried
TURNOUT_MIN = 5  # answered Households before their turnout counts
DEADLINE_BEFORE_C = 21  # days: the default RSVP Deadline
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


def _ceremony(conn: sa.Connection, ceremony_id) -> dict:
    found = None if ceremony_id is None else ceremonies.ceremony(conn, ceremony_id)
    if found is None:
        raise _not_found()
    return found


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
    # What the baseline reads about their Household:
    household_side: str
    home_city: str | None
    elsewhere: frozenset[str]  # the answers it gave for other Ceremonies
    proposer_id: uuid.UUID | None
    circles: frozenset[uuid.UUID]  # the Proposers (of anyone invited here) whose Circle holds it


@dataclass(frozen=True)
class Rates:
    """The baseline's rates, as whole percents."""

    answered_elsewhere: int = 90
    local_silent: int = 60
    out_of_town_silent: int = 35


RATE_NAMES = tuple(field.name for field in dataclass_fields(Rates))


@dataclass(frozen=True)
class Estimate:
    rule: str  # one of RULES
    chance: Fraction  # exact, so that 10 × 60% is 6 and never rounds up to 7
    blended: bool  # averaged with turnout


def invitees(conn: sa.Connection, ceremony_id, today: date) -> list[Invitee]:
    invited, params = invited_guests(ceremony_id)
    answered, more = answers_for(ceremony_id)
    rows = conn.execute(
        sa.text(
            "SELECT g.id, g.household_id, g.side, g.diet, g.food_needs, g.birth_date, g.stated_age, a.answer,"
            " h.default_side, h.home_city, h.proposer_id"
            f" FROM ({invited}) i JOIN guests g ON g.id = i.guest_id JOIN households h ON h.id = g.household_id"
            f" LEFT JOIN ({answered}) a ON a.guest_id = g.id"
        ),
        {**params, **more},
    ).all()
    edges, reference = planning_settings.bands(conn), first_ceremony_date(conn, today)
    elsewhere_sql, else_params = answers_elsewhere(ceremony_id)
    elsewhere: dict[uuid.UUID, set[str]] = {}
    for r in conn.execute(sa.text(elsewhere_sql), else_params):
        elsewhere.setdefault(r.household_id, set()).add(r.answer)
    circles = _circles(conn, {r.proposer_id for r in rows if r.proposer_id}, {r.household_id for r in rows})
    return [
        Invitee(
            r.id, r.household_id, r.side, r.diet or "veg", tuple(r.food_needs),
            age_group(edges, r.birth_date, r.stated_age, reference), r.answer,
            r.default_side, r.home_city, frozenset(elsewhere.get(r.household_id, ())), r.proposer_id,
            frozenset(circles.get(r.household_id, ())),
        )
        for r in rows
    ]


def _circles(conn: sa.Connection, proposers: set, households: set) -> dict[uuid.UUID, set[uuid.UUID]]:
    """For each of these Households, which of these Proposers have it in their Circle (access.py's one definition)."""
    found: dict[uuid.UUID, set[uuid.UUID]] = {}
    for proposer in proposers:
        clause, params = Reach(circle_of=proposer).clause("h")
        rows = conn.execute(
            sa.text(f"SELECT h.id FROM households h WHERE h.id = ANY(:ids) AND {clause}"),
            {**params, "ids": list(households)},
        )
        for row in rows:
            found.setdefault(row.id, set()).add(proposer)
    return found


def is_local(guest: Invitee, city: str) -> bool:
    """Their Household's home city is the Ceremony's, case-insensitive."""
    home = (guest.home_city or "").strip().casefold()
    return bool(home) and home == city.strip().casefold()


def leaves_infants_out(kind: str, include_infants: bool) -> bool:
    """Meals always (Infants get no plate); the other Kinds unless the Item includes them."""
    return kind == "meals" or not include_infants


def _rule(guest: Invitee, city: str) -> str:
    if "attending" in guest.elsewhere:
        return "answered_elsewhere"
    return "local_silent" if is_local(guest, city) else "out_of_town_silent"


def baseline(guests: Iterable[Invitee], rates: Rates, city: str) -> dict[uuid.UUID, Estimate]:
    """An Estimate for each unanswered Guest of `guests`, which is everyone invited (turnout is read off
    them too). `city` is the Ceremony's."""
    households: dict[uuid.UUID, list[Invitee]] = {}
    for g in guests:
        households.setdefault(g.household_id, []).append(g)
    answered = [members for members in households.values() if all(g.answer for g in members)]
    turnouts: dict[tuple, Fraction | None] = {}

    def turnout(side: str, proposer) -> Fraction | None:
        if proposer is None:
            return None
        if (side, proposer) not in turnouts:
            alike = [m for m in answered if m[0].household_side == side and proposer in m[0].circles]
            asked = [g for members in alike for g in members]
            turnouts[side, proposer] = (
                Fraction(sum(g.answer == "attending" for g in asked), len(asked)) if len(alike) >= TURNOUT_MIN else None
            )
        return turnouts[side, proposer]

    found = {}
    for members in households.values():
        for g in members:
            if g.answer is not None:
                continue
            rule = _rule(g, city)
            chance, share = Fraction(getattr(rates, rule), 100), turnout(g.household_side, g.proposer_id)
            found[g.guest_id] = Estimate(rule, chance if share is None else (chance + share) / 2, share is not None)
    return found


def tally(guests: Iterable[Invitee], kind: str, include_infants: bool, city: str, rates: Rates) -> dict:
    """`{confirmed, expected, maximum, by_diet, by_food_need, by_side, plates, explanation}`; each split's
    and each plate's value is `{confirmed, expected, maximum}`. `plates` is None for Kinds other than
    Meals. `guests` is everyone invited."""
    guests = list(guests)
    estimates = baseline(guests, rates, city)
    invited = [g for g in guests if g.answer != "not_attending"]  # the ceiling
    without_infants = leaves_infants_out(kind, include_infants)
    counted = [g for g in invited if not (without_infants and g.age_group == "infant")]

    def measures(members: list[Invitee]) -> dict:
        confirmed = sum(g.answer == "attending" for g in members)
        likely = sum((estimates[g.guest_id].chance for g in members if g.answer is None), Fraction(0))
        return {"confirmed": confirmed, "expected": confirmed + math.ceil(likely), "maximum": len(members)}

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
        "explanation": _explanation([g for g in counted if g.answer is None], estimates, rates, total),
    }


def _explanation(unanswered: list[Invitee], estimates: dict, rates: Rates, total: dict) -> dict:
    """Where Expected comes from, as counts only: per rule its Households, Guests, set rate, how many of
    those Households were blended with turnout, and the Guests it adds (to one decimal)."""
    groups = []
    for rule in RULES:
        members = [g for g in unanswered if estimates[g.guest_id].rule == rule]
        if not members:
            continue
        groups.append({
            "rule": rule,
            "households": len({g.household_id for g in members}),
            "guests": len(members),
            "rate": getattr(rates, rule),
            "blended_households": len({g.household_id for g in members if estimates[g.guest_id].blended}),
            "likely": round(float(sum(estimates[g.guest_id].chance for g in members)), 1),
        })
    return {"added": total["expected"] - total["confirmed"], "unanswered": len(unanswered), "groups": groups}


# ---- the rates -------------------------------------------------------------------------------------


def rates(conn: sa.Connection, lock: bool = False) -> Rates:
    row = conn.execute(
        sa.text(f"SELECT {', '.join(RATE_NAMES)} FROM headcount_rates WHERE id = 1" + (" FOR UPDATE" if lock else ""))
    ).one()
    return Rates(**row._asdict())


def change_rates(conn: sa.Connection, body, by) -> list[str]:
    """Set any of the rates (whole percents, 0 to 100); returns the names that changed. All or nothing."""
    body = body if isinstance(body, dict) else {}
    wrong = {key: "unknown" for key in body if key not in RATE_NAMES}
    for name in RATE_NAMES:
        value = body.get(name)
        if name in body and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100):
            wrong[name] = "invalid"
    if wrong or not body:
        raise HeadcountError("invalid_request", 422, wrong or None)
    old = asdict(rates(conn, lock=True))
    changed = [name for name in RATE_NAMES if name in body and body[name] != old[name]]
    if changed:
        new = {**old, **body}
        sets = ", ".join(f"{name} = :{name}" for name in RATE_NAMES)
        conn.execute(
            sa.text(f"UPDATE headcount_rates SET {sets}, updated_at = now(), updated_by = :by WHERE id = 1"),
            {**new, "by": by.id},
        )
        for name in changed:
            planning_settings.record_change(conn, f"rate_{name}", old[name], new[name], by)
    return changed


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
    return proposal_and_question(conn, item_id, today)[0]


def proposal_and_question(conn: sa.Connection, item_id, today: date) -> tuple[dict, dict | None]:
    """The Proposed Headcount, and the de-identified aggregates to ask the estimator about; None when
    there is nothing to ask (nobody counted is still unanswered)."""
    from . import headcount_ai  # it reads `Invitee` from here

    row = _item(conn, item_id)
    ceremony = _ceremony(conn, row.ceremony_id)
    guests = invitees(conn, row.ceremony_id, today)
    numbers = tally(guests, row.kind, row.include_infants, ceremony["city"], rates(conn))
    found = {"item": _shape(row), **numbers, "ai": None}
    if numbers["explanation"]["unanswered"] == 0:
        return found, None
    # RSVP Deadlines (#319) aren't built: the default, C - 21, stands in for every Ceremony's.
    first = ceremonies.first_ceremony_date(conn)
    question = headcount_ai.aggregates(
        guests, row.kind, row.include_infants,
        city=ceremony["city"],
        days_to_ceremony=(date.fromisoformat(ceremony["date"]) - today).days if ceremony["date"] else None,
        days_to_rsvp_deadline=(first - timedelta(days=DEADLINE_BEFORE_C) - today).days if first else None,
    )
    return found, question


# ---- the fallback switch ----------------------------------------------------------------------------


def ai_fallback(conn: sa.Connection, lock: bool = False) -> bool:
    """Whether the aggregates may go to a model outside India (the Super Admin's setting; off by default)."""
    return conn.execute(
        sa.text("SELECT ai_fallback FROM headcount_rates WHERE id = 1" + (" FOR UPDATE" if lock else ""))
    ).scalar_one()


def change_ai_fallback(conn: sa.Connection, on: bool, by) -> bool:
    """Returns whether it changed; a change goes in the settings history."""
    if ai_fallback(conn, lock=True) == on:
        return False
    conn.execute(
        sa.text("UPDATE headcount_rates SET ai_fallback = :on, updated_at = now(), updated_by = :by WHERE id = 1"),
        {"on": on, "by": by.id},
    )
    planning_settings.record_text_change(conn, "ai_fallback", "off" if on else "on", "on" if on else "off", by)
    return True
