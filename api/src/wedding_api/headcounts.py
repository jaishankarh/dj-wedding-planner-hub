"""The Headcount module (Spec 6c.1; ADR-018, ADR-023): Headcount Items and their Proposed Headcount.

    items(conn, ceremony_id)                          a Ceremony's Items, oldest first
    add_item(conn, ceremony_id, body, by, now)        {name, kind, include_infants?, vendor_id?}
    edit_item(conn, item_id, body, actor)             {name?, include_infants?, vendor_id?}; never the Kind
    vendor_sheet(conn, vendor_id, ceremony_id)        what a Vendor is given: Finalized numbers only (#325)
    remove_item(conn, item_id, actor, now)            marked removed; refused once finalized
    save(conn, item_id, body, actor, now)             revise or finalize the Headcount (#317)
    headcount(conn, item_id, today)                   the saved number, finalized or not, moved or not
    history(conn, item_id)                            the changes since first finalizing, newest first
    status(conn, today, ceremony_id=None)             every Item: finalized or not, moved (the Digest)
    proposal(conn, item_id, today)                    the Proposed Headcount of one Item
    proposal_and_question(conn, item_id, today)       the same, and what to ask the AI estimator
    ai_fallback(conn), change_ai_fallback(conn, on, by)  the Super Admin's fallback switch

    invited_guest_facts(conn, ceremony_id, today)     who is counted: one `InvitedGuest` per invited Guest
    baseline(guests, rates, city)                   each unanswered Guest's chance of coming, pure
    tally(guests, kind, include_infants, city, rates)  the counting rules, a pure function over them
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
  up. Its Diet parts, Side parts and (Meals) adult and child plates are apportioned by largest
  remainder so each set adds up to it; a Food Need isn't a part and is rounded up on its own.
  `explanation` says where the chances came from;
- `ai` is null here: the route fills it from the estimator (`headcount_ai.py` builds what it is sent,
  ADR-018), so a model is never called inside a database connection.

The baseline, for each unanswered Guest, takes the first rule that fits: their Household answered
attending another Ceremony (`answered_elsewhere`); else its home city is the Ceremony's city,
case-insensitive (`local_silent`); else `out_of_town_silent`. Once TURNOUT_MIN Households of the same
Side and in the Proposer's Circle have answered for this Ceremony (every invited Guest answered), the
rate is averaged with the share of their Guests attending.

A **Headcount** is the number and its Diet, Food Need and plate split that staff save for an Item:
`proposed` while being revised, `finalized` once it is the number the Vendor gets. From the first
finalizing, every change needs a note and goes into `headcount_changes` (append-only). It has
**moved since finalized** when the Expected number differs from it by more than 5% or 5 people.
The Super Admin may override it (kind `headcount`, registered at the foot of this module); while the
override lasts only the Super Admin may edit or remove its Item. A finalized Item keeps its name and
Infants setting, and its Vendor once it has one.

Health Notes are never read here (ADR-023): this module doesn't import `health_notes`, and Spec 2.4's
exposure guard walks its routes.

Errors are `HeadcountError(code, status)`; an unknown or removed Item or Ceremony is `not_found`;
`save`, `edit_item` and
`remove_item` raise `override_lock.Overridden` for anyone but the Super Admin on an overridden Headcount.
Nothing here logs: the routes log ids and counts only (ADR-021).
"""

from __future__ import annotations

import json
import math
import uuid
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields as dataclass_fields
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction

import sqlalchemy as sa

from . import ceremonies, override_lock, overrides, planning_settings, vendors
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
EDITABLE = ("name", "include_infants", "vendor_id")
OVERRIDE = "headcount"  # the Super Admin Override kind; its target is the Item's id
OVERRIDE_NOTE = "Super Admin Override"  # the change's note: the reason stays with the Super Admin
PLATES = ("adult", "child", "infant")
SPLITS = {"by_diet": DIETS, "by_food_need": FOOD_NEEDS}
NUMBER_MAX = 100_000
NOTE_MAX = 200
SAVE_FIELDS = ("number", "split", "finalize", "note")


class HeadcountError(Exception):
    def __init__(self, code: str, status: int = 422, fields: dict[str, str] | None = None):
        super().__init__(code)
        self.code, self.status, self.fields = code, status, fields


def _not_found() -> HeadcountError:
    return HeadcountError("not_found", 404)


_COLUMNS = "id, ceremony_id, kind, name, include_infants, vendor_id"


def _shape(row) -> dict:
    return {
        "id": str(row.id), "ceremony_id": str(row.ceremony_id), "name": row.name, "kind": row.kind,
        "include_infants": row.include_infants, "vendor_id": str(row.vendor_id) if row.vendor_id else None,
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
    values = _checked(values, values["kind"])
    vendor = _vendor_link(conn, body.get("vendor_id"), ceremony_id)
    row = conn.execute(
        sa.text(
            "INSERT INTO headcount_items (id, ceremony_id, kind, name, include_infants, vendor_id, created_by, created_at)"
            f" VALUES (:id, :c, :kind, :name, :include_infants, :vendor_id, :by, :at) RETURNING {_COLUMNS}"
        ),
        {"id": uuid.uuid4(), "c": ceremony_id, "by": by, "at": now, "vendor_id": vendor, **values},
    ).one()
    return _shape(row)


def edit_item(conn: sa.Connection, item_id, body, actor) -> dict:
    """Rename it, change whether it includes Infants, or link its Vendor. Any other field (the Kind) is
    refused. Once finalized, the only change left is linking a first Vendor, so its number can reach a
    Vendor sheet; sending a value the Item already has changes nothing."""
    row = _item(conn, item_id, lock=True)
    override_lock.check(conn, OVERRIDE, str(row.id), actor)
    body = body if isinstance(body, dict) else {}
    unknown = {key: "not_editable" for key in body if key not in EDITABLE}
    if unknown or not body:
        raise HeadcountError("invalid_request", 422, unknown or None)
    values = _checked(body, row.kind)
    if "vendor_id" in values:
        values["vendor_id"] = _vendor_link(conn, values["vendor_id"], row.ceremony_id)
    changes = {key: value for key, value in values.items() if value != getattr(row, key)}
    if not changes:
        return _shape(row)
    if _is_final(_saved(conn, row.id)) and (set(changes) != {"vendor_id"} or row.vendor_id is not None):
        raise HeadcountError("finalized", 409)
    sets = ", ".join(f"{key} = :{key}" for key in changes)
    changed = conn.execute(
        sa.text(f"UPDATE headcount_items SET {sets} WHERE id = :id RETURNING {_COLUMNS}"), {**changes, "id": row.id}
    ).one()
    return _shape(changed)


def remove_item(conn: sa.Connection, item_id, actor, now: datetime) -> dict:
    row = _item(conn, item_id, lock=True)
    override_lock.check(conn, OVERRIDE, str(row.id), actor)
    if _is_final(_saved(conn, row.id)):
        raise HeadcountError("finalized", 409)
    conn.execute(
        sa.text("UPDATE headcount_items SET removed_at = :at, removed_by = :by, vendor_id = NULL WHERE id = :id"),
        {"at": now, "by": actor.id, "id": row.id},
    )
    return _shape(row)


def _vendor_link(conn: sa.Connection, value, ceremony_id) -> uuid.UUID | None:
    """The Vendor id to link (null for none); only a Vendor that serves the Item's Ceremony."""
    if value is None:
        return None
    try:
        found = uuid.UUID(value)
    except (TypeError, ValueError, AttributeError):
        found = None
    if found is None or not vendors.serves(conn, found, ceremony_id, lock=True):
        raise HeadcountError("invalid_request", 422, {"vendor_id": "not_serving"})
    return found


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
class InvitedGuest:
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


def invited_guest_facts(conn: sa.Connection, ceremony_id, today: date) -> list[InvitedGuest]:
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
        InvitedGuest(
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


def is_local(guest: InvitedGuest, city: str) -> bool:
    """Their Household's home city is the Ceremony's, case-insensitive."""
    home = (guest.home_city or "").strip().casefold()
    return bool(home) and home == city.strip().casefold()


def leaves_infants_out(kind: str, include_infants: bool) -> bool:
    """Meals always (Infants get no plate); the other Kinds unless the Item includes them."""
    return kind == "meals" or not include_infants


def _rule(guest: InvitedGuest, city: str) -> str:
    if "attending" in guest.elsewhere:
        return "answered_elsewhere"
    return "local_silent" if is_local(guest, city) else "out_of_town_silent"


def baseline(guests: Iterable[InvitedGuest], rates: Rates, city: str) -> dict[uuid.UUID, Estimate]:
    """An Estimate for each unanswered Guest of `guests`, which is everyone invited (turnout is read off
    them too). `city` is the Ceremony's."""
    households: dict[uuid.UUID, list[InvitedGuest]] = {}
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


def _apportion(likely: dict[str, Fraction]) -> dict[str, int]:
    """Whole numbers adding up to the sum of `likely` rounded up, by largest remainder (a tie goes to the
    first key). No part gets more than its own value rounded up."""
    shares = {key: math.floor(value) for key, value in likely.items()}
    left = math.ceil(sum(likely.values(), Fraction(0))) - sum(shares.values())
    for key in sorted(likely, key=lambda key: shares[key] - likely[key])[:left]:
        shares[key] += 1
    return shares


def tally(guests: Iterable[InvitedGuest], kind: str, include_infants: bool, city: str, rates: Rates) -> dict:
    """`{confirmed, expected, maximum, by_diet, by_food_need, by_side, plates, explanation}`; each split's
    and each plate's value is `{confirmed, expected, maximum}`. `plates` is None for Kinds other than
    Meals. `guests` is everyone invited."""
    guests = list(guests)
    estimates = baseline(guests, rates, city)
    invited = [g for g in guests if g.answer != "not_attending"]  # the ceiling
    without_infants = leaves_infants_out(kind, include_infants)
    counted = [g for g in invited if not (without_infants and g.age_group == "infant")]

    def likely(members: list[InvitedGuest]) -> Fraction:
        return sum((estimates[g.guest_id].chance for g in members if g.answer is None), Fraction(0))

    def cell(members: list[InvitedGuest], added: int) -> dict:
        confirmed = sum(g.answer == "attending" for g in members)
        return {"confirmed": confirmed, "expected": confirmed + added, "maximum": len(members)}

    def measures(members: list[InvitedGuest]) -> dict:
        return cell(members, math.ceil(likely(members)))

    def parts(groups: dict[str, list[InvitedGuest]]) -> dict:
        """Measures for groups that partition the counted Guests: their Expected add up to the total's."""
        shares = _apportion({key: likely(members) for key, members in groups.items()})
        return {key: cell(members, shares[key]) for key, members in groups.items()}

    total = measures(counted)
    plates = None
    if kind == "meals":
        plates = {
            **parts({
                "adult": [g for g in counted if g.age_group in ("adult", "teen")],
                "child": [g for g in counted if g.age_group == "child"],
            }),
            "infant": measures([g for g in invited if g.age_group == "infant"]),
        }
    return {
        **total,
        "by_diet": parts({diet: [g for g in counted if g.diet == diet] for diet in DIETS}),
        "by_food_need": {need: measures([g for g in counted if need in g.food_needs]) for need in FOOD_NEEDS},
        "by_side": parts({side: [g for g in counted if g.side == side] for side in SIDES}),
        "plates": plates,
        "explanation": _explanation([g for g in counted if g.answer is None], estimates, rates, total),
    }


def _explanation(unanswered: list[InvitedGuest], estimates: dict, rates: Rates, total: dict) -> dict:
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
    from . import headcount_ai  # it reads `InvitedGuest` from here

    row = _item(conn, item_id)
    ceremony = _ceremony(conn, row.ceremony_id)
    guests = invited_guest_facts(conn, row.ceremony_id, today)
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


# ---- the Headcount: revise, finalize, history, status (#317) -----------------------------------------


def moved_since_finalized(finalized: int, expected: int) -> bool:
    """Whether Expected is now more than 5% or 5 people away from the Finalized number."""
    away = abs(expected - finalized)
    return away > 5 or away * 20 > finalized


def _saved(conn: sa.Connection, item_id):
    return conn.execute(
        sa.text(
            "SELECT h.state, h.number, h.split, h.finalized_at, u.name AS finalized_by FROM headcounts h"
            " LEFT JOIN users u ON u.id = h.finalized_by WHERE h.item_id = :id"
        ),
        {"id": item_id},
    ).one_or_none()


def _is_final(saved) -> bool:
    return saved is not None and saved.state == "finalized"


def _count_or_none(value) -> int | None:
    return value if type(value) is int and 0 <= value <= NUMBER_MAX else None


def _split(value) -> dict | None:
    """`{by_diet, by_food_need, plates}` with every key and only whole counts (plates may be null or
    left out), in canonical form; None if it isn't one. The parts needn't add up to the number."""
    if not isinstance(value, dict) or set(value) - {*SPLITS, "plates"}:
        return None
    wanted = dict(SPLITS)
    if value.get("plates") is not None:
        wanted["plates"] = PLATES
    found: dict = {"plates": None}
    for part, keys in wanted.items():
        counts = value.get(part)
        if not isinstance(counts, dict) or set(counts) != set(keys):
            return None
        if any(_count_or_none(n) is None for n in counts.values()):
            return None
        found[part] = {key: counts[key] for key in keys}
    return found


def _fits(split: dict | None, kind: str) -> bool:
    """Meals split into plates; the other Kinds don't."""
    return split is not None and (split["plates"] is not None) == (kind == "meals")


def _checked_save(body, kind: str) -> tuple[int, dict, bool, str | None]:
    body = body if isinstance(body, dict) else {}
    number, split = _count_or_none(body.get("number")), _split(body.get("split"))
    finalize, note = body.get("finalize", False), body.get("note")
    fields = {key: "unknown" for key in body if key not in SAVE_FIELDS}
    if number is None:
        fields["number"] = "invalid"
    if not _fits(split, kind):
        fields["split"] = "invalid"
    if not isinstance(finalize, bool):
        fields["finalize"] = "invalid"
    if note is not None and not (isinstance(note, str) and len(note.strip()) <= NOTE_MAX):
        fields["note"] = "invalid"
    if fields:
        raise HeadcountError("invalid_request", 422, fields)
    return number, split, finalize, (note or "").strip() or None


def save(conn: sa.Connection, item_id, body, actor, now: datetime) -> tuple[str | None, str, int]:
    """Revise or finalize `{number, split, finalize?, note?}`. Once finalized it stays so, and a change
    needs a note and is logged. Returns (what happened: "revised", "finalized", "changed" or None for
    nothing, the Ceremony's id, the number). The lock check comes before the body is read."""
    row = _item(conn, item_id, lock=True)
    override_lock.check(conn, OVERRIDE, str(row.id), actor)
    number, split, finalize, note = _checked_save(body, row.kind)
    return _write(conn, row, number, split, finalize, note, actor, now), str(row.ceremony_id), number


def _write(conn, row, number: int, split: dict, finalize: bool, note: str | None, actor, now: datetime) -> str | None:
    old = _saved(conn, row.id)
    was_final = _is_final(old)
    if was_final:
        if (old.number, old.split) == (number, split):
            return None
        if note is None:
            raise HeadcountError("invalid_request", 422, {"note": "required"})
    final = was_final or finalize
    conn.execute(
        sa.text(
            "INSERT INTO headcounts (item_id, state, number, split, finalized_by, finalized_at)"
            " VALUES (:id, :state, :number, CAST(:split AS jsonb), :by, :at)"
            " ON CONFLICT (item_id) DO UPDATE SET state = excluded.state, number = excluded.number,"
            " split = excluded.split, finalized_by = excluded.finalized_by, finalized_at = excluded.finalized_at"
        ),
        {
            "id": row.id, "state": "finalized" if final else "proposed", "number": number, "split": json.dumps(split),
            "by": actor.id if final else None, "at": now if final else None,
        },
    )
    if not final:
        return "revised"
    conn.execute(
        sa.text(
            "INSERT INTO headcount_changes (item_id, actor_id, from_value, to_value, note, at)"
            " VALUES (:id, :by, CAST(:old AS jsonb), CAST(:new AS jsonb), :note, :at)"
        ),
        {
            "id": row.id, "by": actor.id, "at": now, "note": note,
            "old": json.dumps({"number": old.number, "split": old.split}) if was_final else None,
            "new": json.dumps({"number": number, "split": split}),
        },
    )
    return "changed" if was_final else "finalized"


def history(conn: sa.Connection, item_id) -> list[dict]:
    """`[{at, by, from, to, note}]`, newest first; `from` is null for the first finalizing."""
    row = _item(conn, item_id)
    changes = conn.execute(
        sa.text(
            "SELECT c.at, u.name, c.from_value, c.to_value, c.note FROM headcount_changes c"
            " JOIN users u ON u.id = c.actor_id WHERE c.item_id = :id ORDER BY c.id DESC"
        ),
        {"id": row.id},
    )
    return [
        {"at": c.at.isoformat(), "by": c.name, "from": c.from_value, "to": c.to_value, "note": c.note}
        for c in changes
    ]


def _moved(conn: sa.Connection, rows: list, saved: dict, today: date) -> set[uuid.UUID]:
    """Which of these Items have moved since finalized; each Ceremony's Guests are read once."""
    found, guests, set_rates = set(), {}, None
    for row in rows:
        kept = saved.get(row.id)
        if not _is_final(kept):
            continue
        if row.ceremony_id not in guests:
            guests[row.ceremony_id] = invited_guest_facts(conn, row.ceremony_id, today)
        set_rates = set_rates or rates(conn)
        city = _ceremony(conn, row.ceremony_id)["city"]
        expected = tally(guests[row.ceremony_id], row.kind, row.include_infants, city, set_rates)["expected"]
        if moved_since_finalized(kept.number, expected):
            found.add(row.id)
    return found


def headcount(conn: sa.Connection, item_id, today: date) -> dict:
    """`{state, number, split, finalized_at, finalized_by, moved_since_finalized, override}`;
    number and split are null until someone saves one. `override` is `{since}` or null."""
    row = _item(conn, item_id)
    kept = _saved(conn, row.id)
    return {
        "state": kept.state if kept else "proposed",
        "number": kept.number if kept else None,
        "split": kept.split if kept else None,
        "finalized_at": kept.finalized_at.isoformat() if kept and kept.finalized_at else None,
        "finalized_by": kept.finalized_by if kept else None,
        "moved_since_finalized": row.id in _moved(conn, [row], {row.id: kept}, today),
        "override": override_lock.status(conn, OVERRIDE, [row.id]).get(str(row.id)),
    }


def status(conn: sa.Connection, today: date, ceremony_id=None) -> list[dict]:
    """`[{item_id, ceremony_id, finalized, number, moved_since_finalized}]` for every live Item of the
    listed Ceremonies (or of one), in programme order then oldest first. `number` is the Finalized
    number, null until finalized. Read by the Planning Digest (Spec 6b.1)."""
    rows = conn.execute(
        sa.text(
            "SELECT i.id, i.ceremony_id, i.kind, i.include_infants FROM headcount_items i"
            f" JOIN ({ceremonies.LISTED_SQL}) c ON c.id = i.ceremony_id"
            " WHERE i.removed_at IS NULL AND (CAST(:c AS uuid) IS NULL OR i.ceremony_id = :c)"
            f"{ceremonies.PROGRAMME_ORDER}, i.created_at, i.name, i.id"
        ),
        {"c": ceremony_id},
    ).all()
    saved = {
        r.item_id: r
        for r in conn.execute(
            sa.text("SELECT item_id, state, number FROM headcounts WHERE item_id = ANY(:ids)"),
            {"ids": [r.id for r in rows]},
        )
    }
    moved = _moved(conn, rows, saved, today)
    found = []
    for r in rows:
        final = _is_final(saved.get(r.id))
        found.append({
            "item_id": str(r.id), "ceremony_id": str(r.ceremony_id), "finalized": final,
            "number": saved[r.id].number if final else None, "moved_since_finalized": r.id in moved,
        })
    return found


# ---- the Vendor sheet (#325) -------------------------------------------------------------------------


def vendor_sheet(conn: sa.Connection, vendor_id, ceremony_id) -> dict:
    """What one Vendor is given for one Ceremony: each of its Items with the Finalized number and split,
    or `finalized: false` and nulls. Counts only: no names of people, no Side split, no drafts."""
    vendor = None if vendor_id is None else vendors.vendor_get(conn, vendor_id)
    ceremony = _ceremony(conn, ceremony_id)
    if vendor is None or not vendors.serves(conn, vendor_id, ceremony_id):
        raise _not_found()
    rows = conn.execute(
        sa.text(
            "SELECT i.id, i.name, i.kind, h.number, h.split, h.finalized_at FROM headcount_items i"
            " LEFT JOIN headcounts h ON h.item_id = i.id AND h.state = 'finalized'"
            " WHERE i.vendor_id = :v AND i.ceremony_id = :c AND i.removed_at IS NULL"
            " ORDER BY i.created_at, i.name, i.id"
        ),
        {"v": vendor_id, "c": ceremony_id},
    )
    return {
        "vendor": {key: vendor[key] for key in ("id", "name", "kind")},
        "ceremony": {key: ceremony[key] for key in ("id", "name", "date", "start_time", "city")},
        "items": [
            {
                "item_id": str(r.id), "name": r.name, "kind": r.kind, "finalized": r.finalized_at is not None,
                "number": r.number, "split": r.split,
                "finalized_at": r.finalized_at.isoformat() if r.finalized_at else None,
            }
            for r in rows
        ],
    }


# ---- Super Admin Override (kind `headcount`, target the Item's id) -----------------------------------


def _override_item(conn: sa.Connection, target: str, lock: bool = False):
    try:
        return _item(conn, uuid.UUID(target), lock=lock)
    except (ValueError, HeadcountError):
        return None


def _describe(conn: sa.Connection, target: str) -> str | None:
    row = _override_item(conn, target)
    return f"{row.name} · {_ceremony(conn, row.ceremony_id)['name']}" if row else None


def _read(conn: sa.Connection, target: str) -> dict:
    """The Finalized number and split, or nulls while not finalized."""
    row = _override_item(conn, target)
    kept = _saved(conn, row.id) if row else None
    if not _is_final(kept):
        return {"number": None, "split": None}
    return {"number": kept.number, "split": kept.split}


def _validate(value) -> dict:
    if not isinstance(value, dict) or set(value) != {"number", "split"}:
        raise overrides.OverrideError("invalid_value")
    number, split = _count_or_none(value["number"]), _split(value["split"])
    if number is None or split is None:
        raise overrides.OverrideError("invalid_value")
    return {"number": number, "split": split}


def _apply(conn: sa.Connection, target: str, value: dict, by) -> None:
    """Setting it finalizes it, through the same write as everyone's (so it is in the history)."""
    row = _override_item(conn, target, lock=True)
    if not _fits(value["split"], row.kind):
        raise overrides.OverrideError("invalid_value")
    _write(conn, row, value["number"], value["split"], True, OVERRIDE_NOTE, by, datetime.now(UTC))


def _show(value) -> str:
    if not value or value.get("number") is None:
        return "Not finalized"
    diets = value["split"]["by_diet"]
    return f"{value['number']} (Veg {diets['veg']}, Non-veg {diets['non_veg']}, Jain {diets['jain']})"


def _contract_target(conn: sa.Connection) -> str:
    from .seed_headcounts import item_id

    return str(item_id("reception-chairs"))


_CONTRACT_VALUE = {
    "number": 10,
    "split": {
        "by_diet": {diet: 0 for diet in DIETS}, "by_food_need": {need: 0 for need in FOOD_NEEDS}, "plates": None,
    },
}

overrides.register(overrides.Kind(
    name=OVERRIDE, label="Headcount", target_label="Headcount Item",
    describe=_describe, read=_read, validate=_validate, apply=_apply, show=_show,
    contract_target=_contract_target,
    write_routes=(
        overrides.WriteRoute(
            "PUT", "/api/headcount-items/{item_id}/headcount", _CONTRACT_VALUE,
            lambda conn, target: (f"/api/headcount-items/{target}/headcount", {**_CONTRACT_VALUE, "number": 11, "note": "contract"}),
        ),
    ),
))
