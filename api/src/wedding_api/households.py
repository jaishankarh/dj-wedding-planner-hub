"""The Households module (Spec 2.1): the only writer of Households, their Contacts and Guests.

    households = Households(engine, clock)
    households.create(actor_id, body)                         -> Household (dict)
    households.get(household_id)                              -> Household or None
    households.search(q=, side=, language=, limit=, offset=)  -> {households, total}
    households.update(actor_id, household_id, body)           -> Household
    households.add_guest(actor_id, household_id, body)        -> Household
    households.update_guest(actor_id, household_id, guest_id, body) -> Household
    households.history(household_id, limit=, offset=)         -> {entries, total}
    households.remove(actor_id, household_id, body)           -> Household (removed)
    households.remove_guest(actor_id, household_id, guest_id, body) -> Household
    households.add_contact(actor_id, household_id, body)      -> Household + {"contact": Contact}
    households.update_contact(actor_id, household_id, contact_id, body) -> Household
    households.remove_contact(actor_id, household_id, contact_id, body) -> Household
    households.lookup(kind, raw_value)                        -> [{id, name}] (the contact lookup)
    households.within(reach)                                  -> the same, limited to a Reach (access.py)

Planning (Spec 2.2, #126): everything here is about **accepted** Households only; a Proposed,
Rejected or Withdrawn one is not found, listed, looked up or named as sharing a Contact. A Household
created here is proposed and accepted by its creator in one step (its Proposer). `within(reach)`
returns a view whose search, reads and "shared with" lists are limited to the caller's reach, as a
condition joined into each query; routes always call through it.

Every write runs in one transaction that also appends a `household_history` row per change
(actor, how, action, fields with old and new values). Later specs (2.2-2.4, 4.3) call this module
and never write these tables themselves; tickets #136 (Contacts) and #138 (Guest details, removal)
add methods here. Bodies are plain dicts validated here: a bad field raises `Invalid` with one
code per field and never the submitted value. A Household that doesn't exist (or a Guest that
isn't in the Household of the path) raises `NotFound`; a removed one is not found for writes.
`Conflict(code)` is a refusal of the request as a whole (`already_linked`, `already_removed`).

Contacts (#136): a phone or email is one `contacts` row wedding-wide, by its normalised value
(`contact_normalise.py`); postal addresses are a row each. A Contact's value never changes:
correcting one in a Household links the new value (existing or new) and unlinks the old, in that
Household only. Removing unlinks in that Household only. A phone's messaging apps are the
number's own, so they show in every Household that shares it.

Postal addresses carry a country (ISO 3166-1 alpha-2, India by default) and a postal code (a
6-digit PIN in India, free-form elsewhere). A Household's optional Home location is a pin
(`{"lat", "lng"}`) parsed by `home_location.py` from a pasted Google Maps link or typed
coordinates, with no network call; it is set, changed or cleared (null) like any Household field
and recorded in the history as old and new pins.

Nothing here logs: the route layer logs ids only (ADR-021). History holds values because it is a
database record, not a log.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from contextlib import contextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from . import assistance, health_notes, magic_links, planning_settings
from .access import Reach
from .age_groups import age_group, first_ceremony_date
from .contact_normalise import InvalidContact, normalise_email, normalise_phone, normalise_postal
from .home_location import InvalidLocation, parse_home_location

SIDES = ("bride", "groom")
LANGUAGES = ("en", "kn", "ta", "hi")
CHANNELS = ("email", "whatsapp", "signal", "telegram", "hand_delivery", "post")
SOURCE_KEY = "history_source"  # `conn.info` key: the Import Batch whose Apply is writing
HOWS = ("app", "phone", "in_person", "family_list")  # how details were given; "app" = typed in by staff
# How a family told a member of staff they are coming (attendance entered on behalf, #199).
HEARD_HOWS = ("phone", "in_person", "message")
NAME_MAX = 200
CITY_MAX = 100
PAGE_MAX = 200

HOUSEHOLD_FIELDS = ("name", "default_side", "preferred_language", "preferred_channel", "home_city", "home_location")
GUEST_FIELDS = ("name", "side", "diet", "food_needs", "access_needs", "staff_note", "birth_date", "stated_age")
MINOR_DETAILS = ("diet", "food_needs", "access_needs", "birth_date", "stated_age")  # need Enter RSVPs for a minor
AGE_FIELDS = ("birth_date", "stated_age")
AGE_MAX = 120
WEDDING_TZ = ZoneInfo("Asia/Kolkata")
DIETS = ("veg", "non_veg", "jain")  # null = not answered, never Veg
FOOD_NEEDS = ("no_sugar", "low_salt", "satvik", "vegan")
ACCESS_NEEDS = ("wheelchair", "no_stairs", "walking_help")
STAFF_NOTE_MAX = 200
CONTACT_KINDS = ("phone", "email", "postal")
APPS = ("whatsapp", "signal", "telegram")
POSTAL_FIELDS = ("address_lines", "city", "postal_code", "country")

# The Household (alias h) has a Preferred Channel that no live Contact of it can carry.
# Hand Delivery and "not chosen yet" never warn. One definition for read, list and filter.
UNREACHABLE_SQL = (
    "(h.preferred_channel IN ('email', 'post', 'whatsapp', 'signal', 'telegram') AND NOT EXISTS ("
    "SELECT 1 FROM household_contacts uhc JOIN contacts uc ON uc.id = uhc.contact_id"
    " WHERE uhc.household_id = h.id AND uhc.removed_at IS NULL AND ("
    "(h.preferred_channel = 'email' AND uc.kind = 'email')"
    " OR (h.preferred_channel = 'post' AND uc.kind = 'postal')"
    " OR (uc.kind = 'phone' AND h.preferred_channel = ANY(uc.apps)))))"
)

# The Household (alias h) has more live Guests than the live Household Size Cap (lowering the cap removes
# nobody; it only raises this warning). One definition for read, list and filter.
OVER_CAP_SQL = (
    "((SELECT count(*) FROM guests oc WHERE oc.household_id = h.id AND oc.removed_at IS NULL)"
    " > (SELECT household_size_cap FROM planning_settings WHERE id = 1))"
)


# The Household (alias h) has a live email Contact SES reported as bouncing or complained (Spec 4.5, #192).
BOUNCING_SQL = (
    "EXISTS (SELECT 1 FROM household_contacts bhc JOIN contacts bc ON bc.id = bhc.contact_id"
    " WHERE bhc.household_id = h.id AND bhc.removed_at IS NULL AND bc.bounce_state <> 'none')"
)


class Invalid(Exception):
    """One code per bad field, e.g. {"name": "required"}. Never carries a submitted value."""

    def __init__(self, fields: dict[str, str]):
        super().__init__("invalid")
        self.fields = fields


class NotFound(Exception):
    pass


class NeedsEnterRsvps(Exception):
    """A birth date, an age or a minor's details were sent by someone without Enter RSVPs (the fixed 403)."""


class Conflict(Exception):
    """The request as a whole can't be done now, e.g. "already_linked", "already_removed"."""

    def __init__(self, code: str, **details):
        super().__init__(code)
        self.code = code
        self.details = details  # extra facts for the 409 body (never a submitted value)


class HouseholdFull(Conflict):
    """The Household can't take that many more Guests: it has `guest_count` live Guests, the Size Cap is `size_cap`."""

    def __init__(self, size_cap: int, guest_count: int):
        super().__init__("household_full", size_cap=size_cap, guest_count=guest_count)
        self.size_cap = size_cap
        self.guest_count = guest_count


# --- validation: each reader returns the clean value or records a code in `errors` -------------


def _name(value, errors: dict, key: str) -> str | None:
    if not isinstance(value, str) or not value.strip():
        errors[key] = "required"
        return None
    if len(value.strip()) > NAME_MAX:
        errors[key] = "too_long"
        return None
    return " ".join(value.split())


def _choice(value, choices, errors: dict, key: str, code: str, optional: bool = False):
    if value is None and optional:
        return None
    if value not in choices:
        errors[key] = code
        return None
    return value


def _city(value, errors: dict) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        errors["home_city"] = "invalid_city"
        return None
    if len(value.strip()) > CITY_MAX:
        errors["home_city"] = "too_long"
        return None
    return " ".join(value.split())


def _home_location(value, errors: dict) -> dict | None:
    """A pasted Maps link, typed "lat, lng" or {lat, lng} -> {"lat", "lng"}; null or blank clears it."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        lat, lng = parse_home_location(value)
    except InvalidLocation as exc:
        errors["home_location"] = exc.code
        return None
    return {"lat": lat, "lng": lng}


def _stored_location(row) -> dict | None:
    """The Home location of a households row (home_lat, home_lng) as {"lat", "lng"}, or None."""
    if row.home_lat is None:
        return None
    return {"lat": float(row.home_lat), "lng": float(row.home_lng)}


def _location_params(location: dict | None) -> dict:
    return {"home_lat": location["lat"] if location else None, "home_lng": location["lng"] if location else None}


def _household_values(body: dict, errors: dict, partial: bool) -> dict:
    """The Household fields present in `body` (all of them when creating), cleaned."""
    out = {}
    readers = {
        "name": lambda v: _name(v, errors, "name"),
        "default_side": lambda v: _choice(v, SIDES, errors, "default_side", "invalid_side"),
        "preferred_language": lambda v: _choice(v, LANGUAGES, errors, "preferred_language", "invalid_language"),
        "preferred_channel": lambda v: _choice(v, CHANNELS, errors, "preferred_channel", "invalid_channel", optional=True),
        "home_city": lambda v: _city(v, errors),
        "home_location": lambda v: _home_location(v, errors),
    }
    defaults = {"preferred_language": "en", "preferred_channel": None, "home_city": None, "home_location": None}
    for key, read in readers.items():
        if key in body:
            out[key] = read(body[key])
        elif not partial:
            out[key] = defaults[key] if key in defaults else read(None)
    return out


def _birth_date(value, errors: dict, key: str, today: date) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) != 10:
        errors[key] = "invalid_birth_date"
        return None
    try:
        born = date.fromisoformat(value)
    except ValueError:
        errors[key] = "invalid_birth_date"
        return None
    try:
        oldest = today.replace(year=today.year - AGE_MAX)
    except ValueError:  # 29 February
        oldest = today.replace(year=today.year - AGE_MAX, day=28)
    if born > today:
        errors[key] = "birth_date_in_future"
    elif born < oldest:
        errors[key] = "birth_date_too_old"
    return None if key in errors else born


def _stated_age(value, errors: dict, key: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= AGE_MAX:
        errors[key] = "invalid_age"
        return None
    return value


def _ages(body: dict, out: dict, errors: dict, prefix: str, today: date, partial: bool) -> None:
    """Birth date or age (never both). Setting one clears the other; null clears. Not given: unchanged (None on create)."""
    born_key, age_key = f"{prefix}birth_date", f"{prefix}stated_age"
    if "birth_date" in body:
        out["birth_date"] = _birth_date(body["birth_date"], errors, born_key, today)
    if "stated_age" in body:
        out["stated_age"] = _stated_age(body["stated_age"], errors, age_key)
    if body.get("birth_date") is not None and body.get("stated_age") is not None:
        errors[age_key] = "age_and_birth_date"
        return
    if not partial:
        out.setdefault("birth_date", None)
        out.setdefault("stated_age", None)
    elif out.get("birth_date") is not None:
        out["stated_age"] = None
    elif out.get("stated_age") is not None:
        out["birth_date"] = None


def _guest_values(body, errors: dict, prefix: str, default_side: str | None, partial: bool, today: date) -> dict:
    if not isinstance(body, dict):
        errors[prefix.rstrip(".") or "guest"] = "invalid_guest"
        return {}
    out = {}
    if "name" in body or not partial:
        out["name"] = _name(body.get("name"), errors, f"{prefix}name")
    if "side" in body:
        out["side"] = _choice(body["side"], SIDES, errors, f"{prefix}side", "invalid_side")
    elif not partial:
        out["side"] = default_side
    readers = {
        "diet": lambda v: _choice(v, DIETS, errors, f"{prefix}diet", "invalid_diet", optional=True),
        "food_needs": lambda v: _set(v, FOOD_NEEDS, errors, f"{prefix}food_needs", "invalid_food_needs"),
        "access_needs": lambda v: _set(v, ACCESS_NEEDS, errors, f"{prefix}access_needs", "invalid_access_needs"),
        "staff_note": lambda v: _staff_note(v, errors, f"{prefix}staff_note"),
    }
    defaults = {"diet": None, "food_needs": [], "access_needs": [], "staff_note": None}
    for key, read in readers.items():
        if key in body:
            out[key] = read(body[key])
        elif not partial:
            out[key] = defaults[key]
    _ages(body, out, errors, prefix, today, partial)
    return out


def _set(value, choices, errors: dict, key: str, code: str) -> list[str]:
    """A set of choices, returned in the fixed order of `choices`; null or [] is none."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v in choices for v in value):
        errors[key] = code
        return []
    return [c for c in choices if c in value]


def _staff_note(value, errors: dict, key: str) -> str | None:
    """At most 200 characters, trimmed; blank is no note. Never logged (ADR-021)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        errors[key] = "invalid_staff_note"
        return None
    if len(value.strip()) > STAFF_NOTE_MAX:
        errors[key] = "too_long"
        return None
    return value.strip()


def _how(body: dict, errors: dict) -> str:
    return _choice(body.get("how", "app"), HOWS, errors, "how", "invalid_how") or "app"


def _check(errors: dict) -> None:
    if errors:
        raise Invalid(errors)


def _plain(value):
    return value.isoformat() if isinstance(value, date) else value


def _needs_enter_rsvps(guests: list[dict], enter_rsvps: bool) -> None:
    if not enter_rsvps and any(g.get("birth_date") is not None or g.get("stated_age") is not None for g in guests):
        raise NeedsEnterRsvps


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _contact_value(kind: str, body: dict, errors: dict, old=None) -> dict:
    """The normalised value fields: {"value"} for phone and email, the postal fields for postal.
    `old` (a contacts row) fills postal fields the body leaves out when correcting."""
    try:
        if kind == "phone":
            return {"value": normalise_phone(body.get("value"))}
        if kind == "email":
            return {"value": normalise_email(body.get("value"))}
        given = {f: body[f] if f in body else (getattr(old, f) if old is not None else None) for f in POSTAL_FIELDS}
        return normalise_postal(given["address_lines"], given["city"], given["postal_code"], given["country"])
    except InvalidContact as exc:
        errors.update(exc.fields)
        return {}


def _apps(kind: str, body: dict, errors: dict, default) -> list[str] | None:
    """A phone's messaging apps in a fixed order; other kinds take none."""
    if "apps" not in body:
        return default
    apps = body["apps"]
    if not isinstance(apps, list) or not all(isinstance(a, str) and a in APPS for a in apps) or (kind != "phone" and apps):
        errors["apps"] = "invalid_apps"
        return None
    return [a for a in APPS if a in apps]


def _owner(body: dict, errors: dict) -> uuid.UUID | None:
    raw = body.get("owner_guest_id")
    if raw is None:
        return None
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        errors["owner_guest_id"] = "invalid_owner"
        return None


def _str(value) -> str | None:
    return str(value) if value is not None else None


def _shown(kind: str, value: dict) -> dict:
    """What a Contact's value looks like in the history: phone and email {value}, postal its fields."""
    return {"value": value.get("value")} if kind != "postal" else {f: value.get(f) for f in POSTAL_FIELDS}


def _person(user_id, name) -> dict | None:
    return {"id": str(user_id), "name": name} if user_id else None


def _warnings(unreachable, over_cap) -> list[str]:
    return (["unreachable_on_preferred_channel"] if unreachable else []) + (["over_size_cap"] if over_cap else [])


ACCEPTED_SQL = "planning_status = 'accepted'"


def _history_actor(row) -> dict | None:
    """Who made a history entry: a User, or a Magic Link by its plain name. None for seed data."""
    if row.actor_id:
        return {"id": str(row.actor_id), "name": row.actor_name}
    if row.link_id:
        name = f"{row.link_guest}'s Guest Link" if row.link_guest else "Household Link"
        return {"id": str(row.link_id), "name": name, "link": True}
    return None


class Households:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime], reach: Reach | None = None):
        self._engine = engine
        self._clock = clock
        self._reach = reach or Reach(every=True)

    def within(self, reach: Reach) -> Households:
        """This module limited to `reach`: searches, reads and shared-Contact lists see only it."""
        return Households(self._engine, self._clock, reach)

    # --- writes ---------------------------------------------------------------------------------

    def _today(self) -> date:
        return self._clock().astimezone(WEDDING_TZ).date()

    def create(self, actor_id: uuid.UUID, body: dict, enter_rsvps: bool = False) -> dict:
        with self._engine.begin() as conn:
            household_id = self.create_on(conn, actor_id, body, enter_rsvps)
        return self.get(household_id)

    def create_on(self, conn: sa.Connection, actor_id: uuid.UUID, body: dict, enter_rsvps: bool = False) -> uuid.UUID:
        """`create` on the caller's connection and transaction, returning the new id. Bulk Import (Spec 2.3)
        writes a whole batch this way so that it is one transaction; a refusal (`Invalid`, `HouseholdFull`)
        raises and leaves the caller to roll back."""
        errors: dict[str, str] = {}
        values = _household_values(body, errors, partial=False)
        how = _how(body, errors)
        guests_in = body.get("guests") or []
        if not isinstance(guests_in, list):
            errors["guests"] = "invalid_guests"
            guests_in = []
        guests = [
            _guest_values(g, errors, f"guests.{i}.", values.get("default_side"), False, self._today())
            for i, g in enumerate(guests_in)
        ]
        contacts_in = body.get("contacts") or []
        if not isinstance(contacts_in, list):
            errors["contacts"] = "invalid_contacts"
            contacts_in = []
        contacts = [self._new_contact(c, errors, f"contacts.{i}.") for i, c in enumerate(contacts_in)]
        _check(errors)
        _needs_enter_rsvps(guests, enter_rsvps)
        now = self._clock()
        household_id = uuid.uuid4()
        from .planning import check_quota  # Spec 2.2: no way round Quotas (planning imports this module)

        check_quota(conn, actor_id, 1)
        conn.execute(
            sa.text(
                "INSERT INTO households (id, name, default_side, preferred_language, preferred_channel, home_city,"
                " home_lat, home_lng, created_by, created_at, updated_at, planning_status, proposer_id, accepted_by, accepted_at)"
                " VALUES (:id, :name, :default_side, :preferred_language, :preferred_channel, :home_city,"
                " :home_lat, :home_lng, :actor, :now, :now, 'accepted', :actor, :actor, :now)"
            ),
            {"id": household_id, "actor": actor_id, "now": now, **values, **_location_params(values["home_location"])},
        )
        self._record(conn, household_id, actor_id, how, "household_created", {k: [None, v] for k, v in values.items()}, now)
        # Proposed and accepted by its creator in one step (Spec 2.2, story 38): every Household has a Proposer.
        conn.execute(
            sa.text(
                "INSERT INTO proposals (id, household_id, proposer_id, proposed_at, how) VALUES (:id, :h, :actor, :now, 'direct')"
            ),
            {"id": uuid.uuid4(), "h": household_id, "actor": actor_id, "now": now},
        )
        for event in ("proposed", "accepted"):
            conn.execute(
                sa.text(
                    "INSERT INTO planning_history (id, household_id, event, actor_id, proposers, at)"
                    " VALUES (:id, :h, :event, :actor, ARRAY[CAST(:actor AS uuid)], :now)"
                ),
                {"id": uuid.uuid4(), "h": household_id, "event": event, "actor": actor_id, "now": now},
            )
        self.add_guests(conn, household_id, actor_id, how, guests, now)
        for kind, value, apps in contacts:
            contact_id = self._link(conn, household_id, actor_id, kind, value, apps, None, now)
            self._record_contact_added(conn, household_id, actor_id, how, kind, value, apps, None, now, contact_id)
        from . import invitations  # Spec 3.3 builds on this module; imported here, not at the top

        invitations.apply_default_invitations(conn, household_id, actor_id, now)  # accepted in one step: its Default Invitations (#174)
        return household_id

    @staticmethod
    def _new_contact(raw, errors: dict, prefix: str) -> tuple:
        """One Contact given at creation: (kind, normalised value fields, apps). Errors are `contacts.<n>.<field>`."""
        if not isinstance(raw, dict) or raw.get("kind") not in CONTACT_KINDS:
            errors[f"{prefix}kind"] = "invalid_kind"
            return None, {}, []
        kind = raw["kind"]
        inner: dict[str, str] = {}
        value = _contact_value(kind, raw, inner)
        apps = _apps(kind, raw, inner, ["whatsapp"] if kind == "phone" else []) or []
        errors.update({f"{prefix}{k}": v for k, v in inner.items()})
        return kind, value, apps

    @staticmethod
    def _record_contact_added(conn, household_id, actor_id, how, kind, value, apps, owner, now, contact_id) -> None:
        Households._record(
            conn, household_id, actor_id, how, "contact_added",
            {"kind": [None, kind], **{k: [None, v] for k, v in _shown(kind, value).items()},
             **({"apps": [None, apps]} if kind == "phone" else {}), "owner_guest_id": [None, _str(owner)]},
            now, contact_id=contact_id,
        )

    def update(self, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict) -> dict:
        with self._engine.begin() as conn:
            self.update_on(conn, actor_id, household_id, body)
        return self.get(household_id)

    def update_on(self, conn: sa.Connection, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict) -> None:
        """`update` on the caller's connection and transaction (Bulk Import, Spec 2.3, writes through it)."""
        errors: dict[str, str] = {}
        values = _household_values(body, errors, partial=True)
        how = _how(body, errors)
        if not values and not errors:
            errors["body"] = "nothing_to_change"
        _check(errors)
        now = self._clock()
        row = self._lock_household(conn, household_id)
        current = {k: getattr(row, k) for k in HOUSEHOLD_FIELDS if k != "home_location"}
        current["home_location"] = _stored_location(row)
        changes = {k: [current[k], v] for k, v in values.items() if current[k] != v}
        if changes:
            new = {k: v[1] for k, v in changes.items()}
            if "home_location" in new:
                new.update(_location_params(new.pop("home_location")))
            sets = ", ".join(f"{k} = :{k}" for k in new)
            conn.execute(
                sa.text(f"UPDATE households SET {sets}, updated_at = :now WHERE id = :id"),
                {"id": household_id, "now": now, **new},
            )
            self._record(conn, household_id, actor_id, how, "household_changed", changes, now)

    def set_send_each_ceremony_asset(self, actor_id: uuid.UUID, household_id: uuid.UUID, on: bool) -> None:
        """"Send each Ceremony's card separately" (Spec 4.4, #216), with its history entry."""
        with self._engine.begin() as conn:
            self._lock_household(conn, household_id)
            now = self._clock()
            changed = conn.execute(
                sa.text(
                    "UPDATE households SET send_each_ceremony_asset = :on, updated_at = :now"
                    " WHERE id = :id AND send_each_ceremony_asset <> :on RETURNING id"
                ),
                {"id": household_id, "on": on, "now": now},
            ).first()
            if changed:
                self._record(
                    conn, household_id, actor_id, "app", "household_changed", {"send_each_ceremony_asset": [not on, on]}, now
                )

    def add_guest(self, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict, enter_rsvps: bool = False) -> dict:
        with self._engine.begin() as conn:
            self.add_guest_on(conn, actor_id, household_id, body, enter_rsvps)
        return self.get(household_id)

    def add_guest_on(self, conn: sa.Connection, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict, enter_rsvps: bool = False) -> uuid.UUID:
        """`add_guest` on the caller's connection and transaction; returns the new Guest's id."""
        errors: dict[str, str] = {}
        how = _how(body, errors)
        row = self._lock_household(conn, household_id)
        guest = _guest_values(body, errors, "", row.default_side, False, self._today())
        _check(errors)
        _needs_enter_rsvps([guest], enter_rsvps)
        return self.add_guests(conn, household_id, actor_id, how, [guest], self._clock())[0]

    def update_guest(
        self, actor_id: uuid.UUID, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict, enter_rsvps: bool = False
    ) -> dict:
        with self._engine.begin() as conn:
            self.update_guest_on(conn, actor_id, household_id, guest_id, body, enter_rsvps)
        return self.get(household_id)

    def update_guest_on(
        self, conn: sa.Connection, actor_id: uuid.UUID, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict,
        enter_rsvps: bool = False,
    ) -> None:
        """`update_guest` on the caller's connection and transaction."""
        errors: dict[str, str] = {}
        how = _how(body, errors)
        values = _guest_values(body, errors, "", None, True, self._today())
        if not values and not errors:
            errors["body"] = "nothing_to_change"
        _check(errors)
        now = self._clock()
        self._lock_household(conn, household_id)
        row = conn.execute(
            sa.text(
                f"SELECT {', '.join(GUEST_FIELDS)}, minor_age_erased FROM guests"
                " WHERE id = :g AND household_id = :h AND removed_at IS NULL FOR UPDATE"
            ),
            {"g": guest_id, "h": household_id},
        ).one_or_none()
        if row is None:
            raise NotFound
        changes = {k: [getattr(row, k), v] for k, v in values.items() if getattr(row, k) != v}
        if changes and not enter_rsvps:
            edges, reference = self._bands_and_reference(conn)
            was = age_group(edges, row.birth_date, row.stated_age, reference, row.minor_age_erased)
            if any(k in AGE_FIELDS for k in changes) or (was != "adult" and any(k in MINOR_DETAILS for k in changes)):
                raise NeedsEnterRsvps
        if any(k in AGE_FIELDS for k in changes):
            edges, reference = self._bands_and_reference(conn)
            now_group = age_group(
                edges, values.get("birth_date", row.birth_date), values.get("stated_age", row.stated_age), reference
            )
            owns = conn.execute(
                sa.text("SELECT 1 FROM household_contacts WHERE owner_guest_id = :g AND removed_at IS NULL LIMIT 1"),
                {"g": guest_id},
            ).first()
            if now_group != "adult" and owns:
                key = "birth_date" if values.get("birth_date") is not None else "stated_age"
                raise Invalid({key: "minor_cannot_own_contact"})
        if changes:
            sets = ", ".join(f"{k} = :{k}" for k in changes)
            if any(k in AGE_FIELDS for k in changes):
                sets += ", minor_age_erased = false"  # an age is known again
            conn.execute(
                sa.text(
                    f"UPDATE guests SET {sets}, details_entered_by = :actor, details_entered_how = :how,"
                    " details_entered_at = :now, updated_at = :now WHERE id = :id"
                ),
                {"id": guest_id, "now": now, "actor": actor_id, "how": how, **{k: v[1] for k, v in changes.items()}},
            )
            self._record(conn, household_id, actor_id, how, "guest_changed", changes, now, guest_id=guest_id)
        if any(k in AGE_FIELDS for k in changes) and now_group != "adult":  # a minor never has a Guest Link (#205)
            self._revoke_link(conn, household_id, guest_id, actor_id, how, now)

    def remove(self, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict) -> dict:
        """Soft removal of a Household added by mistake: gone from lists and closed to writes, its
        history kept and readable; its Guests' Health Notes are deleted (Spec 2.4) and their
        Requested Assistance Requests Withdrawn. `Conflict("already_removed")` the second time."""
        errors: dict[str, str] = {}
        how = _how(body, errors)
        _check(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            row = conn.execute(
                sa.text(f"SELECT removed_at FROM households WHERE id = :id AND {ACCEPTED_SQL} FOR UPDATE"), {"id": household_id}
            ).one_or_none()
            if row is None:
                raise NotFound
            if row.removed_at is not None:
                raise Conflict("already_removed")
            conn.execute(
                sa.text("UPDATE households SET removed_at = :now, removed_by = :actor, updated_at = :now WHERE id = :id"),
                {"id": household_id, "now": now, "actor": actor_id},
            )
            self._record(conn, household_id, actor_id, how, "household_removed", {"removed": [False, True]}, now)
            health_notes.delete_for_household(conn, household_id, actor_id, now)
            assistance.withdraw_all(conn, household_id, now)
            for link in magic_links.MagicLinks.live_on(conn, household_id):
                self._revoke_link(conn, household_id, link.guest_id, actor_id, how, now)
        return self.get(household_id)

    def remove_guest(self, actor_id: uuid.UUID, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> dict:
        """Soft removal of a Guest added by mistake: gone from the Household, its counts and searches,
        then `NotFound` for writes; history kept. Contacts the Guest owned become the Household's; the
        Guest's Health Note is deleted (Spec 2.4) and Requested Assistance Requests are Withdrawn."""
        errors: dict[str, str] = {}
        how = _how(body, errors)
        _check(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            self._lock_household(conn, household_id)
            found = conn.execute(
                sa.text("SELECT 1 FROM guests WHERE id = :g AND household_id = :h AND removed_at IS NULL FOR UPDATE"),
                {"g": guest_id, "h": household_id},
            ).first()
            if found is None:
                raise NotFound
            conn.execute(
                sa.text("UPDATE guests SET removed_at = :now, removed_by = :actor, updated_at = :now WHERE id = :id"),
                {"id": guest_id, "now": now, "actor": actor_id},
            )
            self._record(conn, household_id, actor_id, how, "guest_removed", {"removed": [False, True]}, now, guest_id=guest_id)
            health_notes.delete_for_guest(conn, guest_id, actor_id, now)
            assistance.withdraw_all(conn, household_id, now, guest_id=guest_id)
            self._revoke_link(conn, household_id, guest_id, actor_id, how, now)
            owned = conn.execute(
                sa.text(
                    "UPDATE household_contacts SET owner_guest_id = NULL, updated_at = :now"
                    " WHERE owner_guest_id = :g AND removed_at IS NULL RETURNING contact_id, household_id"
                ),
                {"g": guest_id, "now": now},
            ).all()
            for link in sorted(owned, key=lambda r: str(r.contact_id)):
                self._record(
                    conn, link.household_id, actor_id, how, "contact_changed", {"owner_guest_id": [str(guest_id), None]}, now,
                    contact_id=link.contact_id,
                )
        return self.get(household_id)

    def add_contact(self, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict, correction: bool = False) -> dict:
        """Link a phone, email or postal address. A phone or email another Household already has is
        the same Contact (its apps gain any ticked here); `Conflict("already_linked")` if this
        Household has it. Returns the Household with `contact` (the linked one, with `shared_with`).
        `correction=True` (an Inviter through their Circle, #130) also stores it in `contact_corrections`."""
        with self._engine.begin() as conn:
            contact_id = self.add_contact_on(conn, actor_id, household_id, body, correction)
        household = self.get(household_id)
        household["contact"] = next(c for c in household["contacts"] if c["id"] == str(contact_id))
        return household

    def add_contact_on(
        self, conn: sa.Connection, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict, correction: bool = False
    ) -> uuid.UUID:
        """`add_contact` on the caller's connection and transaction; returns the linked Contact's id."""
        errors: dict[str, str] = {}
        how = _how(body, errors)
        kind = body.get("kind")
        if kind not in CONTACT_KINDS:
            errors["kind"] = "invalid_kind"
            kind = None
        value = _contact_value(kind, body, errors) if kind else {}
        apps = _apps(kind or "", body, errors, ["whatsapp"] if kind == "phone" else [])
        owner = _owner(body, errors)
        _check(errors)
        now = self._clock()
        self._lock_household(conn, household_id)
        self._check_owner(conn, household_id, owner)
        contact_id = self._link(conn, household_id, actor_id, kind, value, apps, owner, now)
        self._record_contact_added(conn, household_id, actor_id, how, kind, value, apps, owner, now, contact_id)
        if correction:
            self._correction(conn, household_id, contact_id, kind, "added", actor_id, None, {**value, **({"apps": apps} if kind == "phone" else {})}, now)
        return contact_id

    def update_contact(
        self, actor_id: uuid.UUID, household_id: uuid.UUID, contact_id: uuid.UUID, body: dict, correction: bool = False
    ) -> dict:
        """Correct the value (relinks in this Household only), change a phone's apps, or the owner.
        `correction=True` (an Inviter through their Circle, #130) also stores it in `contact_corrections`."""
        errors: dict[str, str] = {}
        how = _how(body, errors)
        now = self._clock()
        with self._engine.begin() as conn:
            self._lock_household(conn, household_id)
            row = conn.execute(
                sa.text(
                    "SELECT hc.id AS link_id, hc.owner_guest_id, c.kind, c.value, c.apps, c.address_lines, c.city,"
                    " c.postal_code, c.country"
                    " FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                    " WHERE hc.household_id = :h AND hc.contact_id = :c AND hc.removed_at IS NULL FOR UPDATE OF hc"
                ),
                {"h": household_id, "c": contact_id},
            ).one_or_none()
            if row is None:
                raise NotFound
            kind = row.kind
            value_fields = ("value",) if kind != "postal" else POSTAL_FIELDS
            old_value = {"value": row.value} if kind != "postal" else {f: getattr(row, f) for f in POSTAL_FIELDS}
            new_value = _contact_value(kind, body, errors, old=row) if any(f in body for f in value_fields) else old_value
            apps = _apps(kind, body, errors, None)
            owner = _owner(body, errors) if "owner_guest_id" in body else row.owner_guest_id
            if not any(f in body for f in (*value_fields, "apps", "owner_guest_id")) and not errors:
                errors["body"] = "nothing_to_change"
            _check(errors)
            self._check_owner(conn, household_id, owner)
            changes: dict = {}
            if owner != row.owner_guest_id:
                changes["owner_guest_id"] = [_str(row.owner_guest_id), _str(owner)]
            if new_value != old_value:
                target_apps = apps if apps is not None else list(row.apps)
                new_id = self._link(conn, household_id, actor_id, kind, new_value, target_apps, owner, now)
                self._unlink(conn, row.link_id, actor_id, now)
                changes = {
                    "contact_id": [str(contact_id), str(new_id)],
                    **{k: [old_value[k], new_value[k]] for k in value_fields if old_value[k] != new_value[k]},
                    **({"apps": [list(row.apps), target_apps]} if apps is not None and apps != list(row.apps) else {}),
                    **changes,
                }
                self._record(conn, household_id, actor_id, how, "contact_corrected", changes, now, contact_id=new_id)
                if correction:
                    self._correction(conn, household_id, new_id, kind, "fixed", actor_id, *self._sides(changes), now)
            else:
                if apps is not None and apps != list(row.apps):
                    conn.execute(sa.text("UPDATE contacts SET apps = :apps WHERE id = :id"), {"apps": apps, "id": contact_id})
                    changes["apps"] = [list(row.apps), apps]
                if "owner_guest_id" in changes:
                    conn.execute(
                        sa.text("UPDATE household_contacts SET owner_guest_id = :o, updated_at = :now WHERE id = :id"),
                        {"o": owner, "now": now, "id": row.link_id},
                    )
                if changes:
                    self._record(conn, household_id, actor_id, how, "contact_changed", changes, now, contact_id=contact_id)
                    if correction:
                        self._correction(conn, household_id, contact_id, kind, "changed", actor_id, *self._sides(changes), now)
        return self.get(household_id)

    def remove_contact(
        self, actor_id: uuid.UUID, household_id: uuid.UUID, contact_id: uuid.UUID, body: dict, correction: bool = False
    ) -> dict:
        """Unlink a Contact from this Household only; other Households keep it.
        `correction=True` (an Inviter through their Circle, #130) also stores it in `contact_corrections`."""
        errors: dict[str, str] = {}
        how = _how(body, errors)
        _check(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            self._lock_household(conn, household_id)
            row = conn.execute(
                sa.text(
                    "SELECT hc.id AS link_id, c.kind, c.value, c.address_lines, c.city, c.postal_code, c.country"
                    " FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                    " WHERE hc.household_id = :h AND hc.contact_id = :c AND hc.removed_at IS NULL FOR UPDATE OF hc"
                ),
                {"h": household_id, "c": contact_id},
            ).one_or_none()
            if row is None:
                raise NotFound
            self._unlink(conn, row.link_id, actor_id, now)
            old = {"value": row.value} if row.kind != "postal" else {f: getattr(row, f) for f in POSTAL_FIELDS}
            self._record(
                conn, household_id, actor_id, how, "contact_removed", {k: [v, None] for k, v in old.items()}, now,
                contact_id=contact_id,
            )
            if correction:
                self._correction(conn, household_id, contact_id, row.kind, "removed", actor_id, old, None, now)
        return self.get(household_id)

    @staticmethod
    def _sides(changes: dict) -> tuple[dict, dict]:
        """({field: old}, {field: new}) of a change set, leaving out the relinked Contact's id."""
        fields = {k: v for k, v in changes.items() if k != "contact_id"}
        return {k: v[0] for k, v in fields.items()}, {k: v[1] for k, v in fields.items()}

    @staticmethod
    def _correction(conn, household_id, contact_id, kind, action, actor_id, old: dict | None, new: dict | None, at: datetime) -> None:
        """One row of the Contact correction record (#130): who, which Contact, the old and new value.
        It holds the personal value itself, so it is read through the access check and never logged."""
        conn.execute(
            sa.text(
                "INSERT INTO contact_corrections (id, household_id, contact_id, kind, action, actor_id, old_value, new_value, at)"
                " VALUES (:id, :household, :contact, :kind, :action, :actor, :old, :new, :at)"
            ).bindparams(sa.bindparam("old", type_=JSONB), sa.bindparam("new", type_=JSONB)),
            {
                "id": uuid.uuid4(), "household": household_id, "contact": contact_id, "kind": kind, "action": action,
                "actor": actor_id, "old": _plain(old) if old is not None else None, "new": _plain(new) if new is not None else None, "at": at,
            },
        )

    # --- the Household Size Cap (#141) ----------------------------------------------------------

    @staticmethod
    def require_room(conn: sa.Connection, household_id: uuid.UUID, count: int) -> None:
        """May this Household take `count` more Guests? The one capacity check (Spec 2.1, ADR-004): it
        locks the Household row for the rest of the transaction, counts every live Guest (Infants
        included; removed ones not), reads the live Size Cap from Spec 1.2's settings and raises
        `HouseholdFull` (409 `household_full`) when live + `count` would pass it. It binds every
        Role, the Super Admin too. Call it, then insert, in the same transaction (or just call
        `add_guests`, which does both): the lock makes two concurrent adds take turns."""
        conn.execute(sa.text("SELECT 1 FROM households WHERE id = :id FOR UPDATE"), {"id": household_id})
        live = conn.execute(
            sa.text("SELECT count(*) FROM guests WHERE household_id = :id AND removed_at IS NULL"), {"id": household_id}
        ).scalar_one()
        cap = planning_settings.size_cap(conn)
        if live + count > cap:
            raise HouseholdFull(cap, live)

    def add_guests(
        self, conn: sa.Connection, household_id, actor_id, how, guests: list[dict], now: datetime, proposer=None
    ) -> list[uuid.UUID]:
        """The only way a Guest is added: `require_room` for all of them, then insert each, with its history
        entry, in the caller's transaction. Staff routes call it through `create` and `add_guest`; Bulk
        Import (Spec 2.3) and the Household Link (Spec 4.3) call it directly with `guests` already validated."""
        self.require_room(conn, household_id, len(guests))
        return [self._insert_guest(conn, household_id, actor_id, how, guest, now, proposer) for guest in guests]

    # --- reads ----------------------------------------------------------------------------------

    def guest_household(self, guest_id: uuid.UUID) -> dict | None:
        """The Household (as `get` gives it, within this module's reach) of a live Guest, or None for
        an unknown or removed Guest, a removed Household or one outside reach (Spec 2.4)."""
        with self._engine.connect() as conn:
            hid = conn.execute(
                sa.text("SELECT household_id FROM guests WHERE id = :g AND removed_at IS NULL"), {"g": guest_id}
            ).scalar()
        found = self.get(hid) if hid is not None else None
        return found if found is not None and not found["removed"] else None

    def get(self, household_id: uuid.UUID) -> dict | None:
        reach_sql, reach_params = self._reach.clause("h")
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.default_side, h.preferred_language, h.preferred_channel, h.home_city, h.home_lat,"
                    " h.home_lng, h.created_at, h.removed_at, h.planning_status, h.proposer_id, p.name AS proposer_name,"
                    " h.accepted_at, h.accepted_by, a.name AS accepted_by_name, h.send_each_ceremony_asset,"
                    f" {UNREACHABLE_SQL} AS unreachable, {OVER_CAP_SQL} AS over_cap FROM households h"
                    " LEFT JOIN users p ON p.id = h.proposer_id LEFT JOIN users a ON a.id = h.accepted_by"
                    f" WHERE h.id = :id AND {reach_sql}"
                ),
                {"id": household_id, **reach_params},
            ).one_or_none()
            if row is None:
                return None
            guests = conn.execute(
                sa.text(
                    "SELECT g.id, g.name, g.side, g.diet, g.food_needs, g.access_needs, g.staff_note, g.origin,"
                    " g.birth_date, g.stated_age, g.minor_age_erased,"
                    " g.details_entered_by, u.name AS entered_by_name, g.details_entered_how, g.details_entered_at"
                    " FROM guests g LEFT JOIN users u ON u.id = g.details_entered_by"
                    " WHERE g.household_id = :id AND g.removed_at IS NULL ORDER BY lower(g.name), g.id"
                ),
                {"id": household_id},
            ).all()
            contacts = self._contacts(conn, household_id, self._reach)
            edges, reference = self._bands_and_reference(conn)
        return {
            "id": str(row.id),
            "name": row.name,
            "default_side": row.default_side,
            "preferred_language": row.preferred_language,
            "preferred_channel": row.preferred_channel,
            "home_city": row.home_city,
            "home_location": _stored_location(row),
            "send_each_ceremony_asset": row.send_each_ceremony_asset,
            "created_at": _iso(row.created_at),
            "removed": row.removed_at is not None,
            "planning_status": row.planning_status,
            "proposer": _person(row.proposer_id, row.proposer_name),
            "accepted": {"by": _person(row.accepted_by, row.accepted_by_name), "at": _iso(row.accepted_at)},
            "guests": [
                {
                    "id": str(g.id),
                    "name": g.name,
                    "side": g.side,
                    "diet": g.diet,
                    "food_needs": list(g.food_needs),
                    "access_needs": list(g.access_needs),
                    "staff_note": g.staff_note,
                    "origin": g.origin,
                    "birth_date": g.birth_date.isoformat() if g.birth_date else None,
                    "stated_age": g.stated_age,
                    "age_group": age_group(edges, g.birth_date, g.stated_age, reference, g.minor_age_erased),
                    "details_entered": {
                        "by": {"id": str(g.details_entered_by), "name": g.entered_by_name} if g.details_entered_by else None,
                        "how": g.details_entered_how,
                        "at": _iso(g.details_entered_at),
                    },
                }
                for g in guests
            ],
            "contacts": contacts,
            "warnings": _warnings(row.unreachable, row.over_cap),
        }

    def search(
        self, q: str | None = None, side: str | None = None, language: str | None = None, limit: int = 50, offset: int = 0,
        unreachable: bool | None = None, over_cap: bool | None = None, not_invited: bool | None = None,
        status_reach: Reach | None = None, invitation_status: str | None = None,
    ) -> dict:
        """Live Households, by name. `q` matches the Household's or a live Guest's name (any case), a
        linked phone (typed any way, or 4+ digits of it) or email (any case); `side` matches the
        default Side or any live Guest's Side; `language` the Preferred Language; `unreachable` the
        Preferred Channel warning; `over_cap` the Size Cap warning (more live Guests than the live cap);
        `not_invited` invited to no Ceremony (Spec 3.3). With `status_reach` (Send to Circle's reach, Spec
        4.4) each row carries its `invitation_status`, and `invitation_status` filters on it."""
        errors: dict[str, str] = {}
        if side is not None:
            _choice(side, SIDES, errors, "side", "invalid_side")
        if language is not None:
            _choice(language, LANGUAGES, errors, "language", "invalid_language")
        if not (1 <= limit <= PAGE_MAX):
            errors["limit"] = "invalid_limit"
        if offset < 0:
            errors["offset"] = "invalid_offset"
        _check(errors)
        reach_sql, reach_params = self._reach.clause("h")
        where = ["h.removed_at IS NULL", reach_sql]
        params: dict = {"limit": limit, "offset": offset, **reach_params}
        if q and q.strip():
            params["q"] = "%" + q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            matches = [
                "lower(h.name) LIKE :q",
                "EXISTS (SELECT 1 FROM guests g WHERE g.household_id = h.id AND g.removed_at IS NULL AND lower(g.name) LIKE :q)",
            ]
            contact_match = self._contact_match(q.strip(), params)
            if contact_match:
                matches.append(
                    "EXISTS (SELECT 1 FROM household_contacts shc JOIN contacts sc ON sc.id = shc.contact_id"
                    f" WHERE shc.household_id = h.id AND shc.removed_at IS NULL AND ({contact_match}))"
                )
            where.append("(" + " OR ".join(matches) + ")")
        if side:
            params["side"] = side
            where.append(
                "(h.default_side = :side OR EXISTS (SELECT 1 FROM guests g WHERE g.household_id = h.id"
                " AND g.removed_at IS NULL AND g.side = :side))"
            )
        if language:
            params["language"] = language
            where.append("h.preferred_language = :language")
        if unreachable is not None:
            where.append(UNREACHABLE_SQL if unreachable else f"NOT {UNREACHABLE_SQL}")
        if over_cap is not None:
            where.append(OVER_CAP_SQL if over_cap else f"NOT {OVER_CAP_SQL}")
        if not_invited is not None:  # invited to no Ceremony (Spec 3.3, #173): the Invitation resolver's answer
            from .invitations import not_invited_anywhere_sql  # imported here: invitations.py builds on this module

            where.append(not_invited_anywhere_sql("h") if not_invited else f"NOT {not_invited_anywhere_sql('h')}")
        join, status_columns = "", ""
        with self._engine.connect() as conn:
            if status_reach is not None:
                from .dispatch import Dispatches, status_condition  # imported here: dispatch.py builds on this module

                status_sql, status_params = Dispatches(self._engine, self._clock).status_query(conn, status_reach)
                join = f" LEFT JOIN ({status_sql}) st ON st.household_id = h.id"
                status_columns = " min(st.status) AS invitation_status, min(st.mode) AS invitation_mode,"
                params.update(status_params)
                if invitation_status is not None:
                    params["invitation_status"] = invitation_status
                    where.append(status_condition(invitation_status))
            clause = " AND ".join(where)
            total = conn.execute(sa.text(f"SELECT count(*) FROM households h{join} WHERE {clause}"), params).scalar_one()
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.default_side, h.preferred_language, h.preferred_channel, h.home_city,"
                    " h.proposer_id, (SELECT u.name FROM users u WHERE u.id = h.proposer_id) AS proposer_name,"
                    " count(g.id) FILTER (WHERE g.side = 'bride') AS bride,"
                    " count(g.id) FILTER (WHERE g.side = 'groom') AS groom,"
                    f"{status_columns} bool_or({UNREACHABLE_SQL}) AS unreachable, bool_or({OVER_CAP_SQL}) AS over_cap,"
                    f" bool_or({BOUNCING_SQL}) AS bouncing_email"
                    f" FROM households h LEFT JOIN guests g ON g.household_id = h.id AND g.removed_at IS NULL{join}"
                    f" WHERE {clause} GROUP BY h.id ORDER BY lower(h.name), h.id LIMIT :limit OFFSET :offset"
                ),
                params,
            ).all()
        return {
            "households": [
                {
                    "id": str(r.id),
                    "name": r.name,
                    "default_side": r.default_side,
                    "preferred_language": r.preferred_language,
                    "preferred_channel": r.preferred_channel,
                    "home_city": r.home_city,
                    "proposer": _person(r.proposer_id, r.proposer_name),
                    "guest_count": r.bride + r.groom,
                    "sides": {"bride": r.bride, "groom": r.groom},
                    "warnings": _warnings(r.unreachable, r.over_cap),
                    "bouncing_email": r.bouncing_email,
                    **(
                        {"invitation_status": {"status": r.invitation_status, "mode": r.invitation_mode}}
                        if status_reach is not None and r.invitation_status is not None else {}
                    ),
                }
                for r in rows
            ],
            "total": total,
        }

    def lookup(self, kind: str, raw_value) -> list[dict]:
        """The contact lookup: which live Households have this phone or email (typed any way)?
        `[{id, name}]` by name; `[]` for a value that isn't a valid phone or email. Specs 2.2
        (merging proposals), 5.1 (Card QR) and 5.3 (reply matching) call this."""
        try:
            value = normalise_phone(raw_value) if kind == "phone" else normalise_email(raw_value) if kind == "email" else None
        except InvalidContact:
            return []
        if value is None:
            return []
        reach_sql, reach_params = self._reach.clause("h")
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name FROM contacts c JOIN household_contacts hc ON hc.contact_id = c.id AND hc.removed_at IS NULL"
                    " JOIN households h ON h.id = hc.household_id AND h.removed_at IS NULL"
                    f" WHERE c.kind = :kind AND c.value = :value AND {reach_sql} ORDER BY lower(h.name), h.id"
                ),
                {"kind": kind, "value": value, **reach_params},
            ).all()
        return [{"id": str(r.id), "name": r.name} for r in rows]

    def history(self, household_id: uuid.UUID, limit: int = 50, offset: int = 0) -> dict:
        """Newest first. Readable for a removed Household too."""
        if not (1 <= limit <= PAGE_MAX) or offset < 0:
            raise Invalid({"limit": "invalid_limit"} if not (1 <= limit <= PAGE_MAX) else {"offset": "invalid_offset"})
        with self._engine.connect() as conn:
            reach_sql, reach_params = self._reach.clause("h")
            found = conn.execute(sa.text(f"SELECT 1 FROM households h WHERE h.id = :id AND {reach_sql}"), {"id": household_id, **reach_params})
            if found.first() is None:
                raise NotFound
            total = conn.execute(
                sa.text("SELECT count(*) FROM household_history WHERE household_id = :id"), {"id": household_id}
            ).scalar_one()
            rows = conn.execute(
                sa.text(
                    "SELECT e.id, e.at, e.action, e.how, e.guest_id, e.contact_id, e.changes, e.actor_id, u.name AS actor_name,"
                    " e.link_id, lg.name AS link_guest"
                    " FROM household_history e LEFT JOIN users u ON u.id = e.actor_id"
                    " LEFT JOIN magic_links ml ON ml.id = e.link_id LEFT JOIN guests lg ON lg.id = ml.guest_id"
                    " WHERE e.household_id = :id ORDER BY e.seq DESC LIMIT :limit OFFSET :offset"
                ),
                {"id": household_id, "limit": limit, "offset": offset},
            ).all()
        return {
            "entries": [
                {
                    "id": str(r.id),
                    "at": _iso(r.at),
                    "action": r.action,
                    "how": r.how,
                    "actor": _history_actor(r),
                    "guest_id": str(r.guest_id) if r.guest_id else None,
                    "contact_id": str(r.contact_id) if r.contact_id else None,
                    "changes": r.changes,
                }
                for r in rows
            ],
            "total": total,
        }

    # --- internals ------------------------------------------------------------------------------

    @classmethod
    def record_link(cls, conn: sa.Connection, household_id, guest_id, actor_id, how: str, action: str, now: datetime) -> None:
        """The Household history entry of a Magic Link change (`link_issued`, `link_reissued`,
        `link_revoked`): the Guest's id for a Guest Link, and which kind; never the token."""
        kind = magic_links.HOUSEHOLD if guest_id is None else magic_links.GUEST
        cls._record(conn, household_id, actor_id, how, action, {"link": [None, kind]}, now, guest_id=guest_id)

    def _revoke_link(self, conn: sa.Connection, household_id, guest_id, actor_id, how: str, now: datetime) -> None:
        """Revokes the live link, if any, with its history entry and log line, in the caller's transaction."""
        if magic_links.revoke_on(conn, household_id, guest_id, by=actor_id, now=now):
            self.record_link(conn, household_id, guest_id, actor_id, how, "link_revoked", now)
            magic_links.log_change("revoked", household_id, guest_id, actor_id)

    def lock(self, conn: sa.Connection, household_id: uuid.UUID) -> None:
        """Locks a live, accepted Household for the caller's transaction (link management); NotFound otherwise."""
        self._lock_household(conn, household_id)

    @staticmethod
    def _lock_household(conn: sa.Connection, household_id: uuid.UUID):
        """The live Household row, locked for the rest of the transaction; NotFound otherwise."""
        row = conn.execute(
            sa.text(
                "SELECT name, default_side, preferred_language, preferred_channel, home_city, home_lat, home_lng"
                f" FROM households WHERE id = :id AND removed_at IS NULL AND {ACCEPTED_SQL} FOR UPDATE"
            ),
            {"id": household_id},
        ).one_or_none()
        if row is None:
            raise NotFound
        return row

    @staticmethod
    def _contacts(conn: sa.Connection, household_id: uuid.UUID, reach: Reach) -> list[dict]:
        """This Household's live Contacts (phones, emails, postal; by value), each with the other
        live Households within `reach` that share it (never a Proposed one, never one outside reach)."""
        reach_sql, reach_params = reach.clause("h")
        rows = conn.execute(
            sa.text(
                "SELECT c.id, c.kind, c.value, c.apps, c.address_lines, c.city, c.postal_code, c.country, hc.owner_guest_id,"
                " c.bounce_state FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                " WHERE hc.household_id = :id AND hc.removed_at IS NULL"
                " ORDER BY array_position(ARRAY['phone', 'email', 'postal'], c.kind), c.value, hc.created_at, c.id"
            ),
            {"id": household_id},
        ).all()
        shared: dict = {}
        if rows:
            for r in conn.execute(
                sa.text(
                    "SELECT hc.contact_id, h.id, h.name FROM household_contacts hc JOIN households h ON h.id = hc.household_id"
                    " WHERE hc.contact_id = ANY(:ids) AND hc.household_id <> :id AND hc.removed_at IS NULL"
                    f" AND h.removed_at IS NULL AND {reach_sql} ORDER BY lower(h.name), h.id"
                ),
                {"ids": [r.id for r in rows], "id": household_id, **reach_params},
            ):
                shared.setdefault(r.contact_id, []).append({"id": str(r.id), "name": r.name})
        return [
            {
                "id": str(r.id), "kind": r.kind, "value": r.value, "apps": list(r.apps),
                "address_lines": r.address_lines, "city": r.city, "postal_code": r.postal_code, "country": r.country,
                "owner_guest_id": _str(r.owner_guest_id), "shared_with": shared.get(r.id, []),
                "bounce_state": r.bounce_state,
            }
            for r in rows
        ]

    @staticmethod
    def _contact_match(q: str, params: dict) -> str | None:
        """SQL (on contacts `sc`) matching a search term as an email (any case) or a phone (typed any
        way, or 4+ of its digits); None if the term looks like neither."""
        try:
            params["q_email"] = normalise_email(q)
            return "sc.kind = 'email' AND sc.value = :q_email"
        except InvalidContact:
            pass
        compact = "".join(ch for ch in q if ch not in " -().")
        digits = compact.lstrip("+")
        if not (digits.isascii() and digits.isdigit() and len(digits) >= 4):
            return None
        params["q_digits"] = "%" + digits + "%"
        match = "sc.kind = 'phone' AND (sc.value LIKE :q_digits"
        try:
            params["q_phone"] = normalise_phone(q)
            match += " OR sc.value = :q_phone"
        except InvalidContact:
            pass
        return match + ")"

    @staticmethod
    def link_guest_ids(
        conn: sa.Connection, household_id: uuid.UUID, guest_id: uuid.UUID | None, now: datetime, lock: bool = False
    ) -> set | None:
        """The live Guests a Magic Link of this Household reaches (Spec 4.3), or None: the Household is removed
        or not accepted, or `guest_id` (a Guest Link's own Guest) is no longer in it or now a minor (who never
        has a Guest Link, even one left live by a moved first Ceremony or changed bands). `lock` holds its row."""
        found = conn.execute(
            sa.text(f"SELECT 1 FROM households WHERE id = :id AND removed_at IS NULL AND {ACCEPTED_SQL}" + (" FOR UPDATE" if lock else "")),
            {"id": household_id},
        ).first()
        if found is None:
            return None
        guests = {g.id: g for g in conn.execute(
            sa.text("SELECT id, birth_date, stated_age, minor_age_erased FROM guests WHERE household_id = :id AND removed_at IS NULL"), {"id": household_id}
        )}
        if guest_id is not None:
            own = guests.get(guest_id)
            if own is None:
                return None
            reference = first_ceremony_date(conn, now.astimezone(WEDDING_TZ).date())
            if age_group(planning_settings.bands(conn), own.birth_date, own.stated_age, reference, own.minor_age_erased) != "adult":
                return None
        return set(guests)

    @staticmethod
    def home_city(conn: sa.Connection, household_id: uuid.UUID) -> str | None:
        """Where the Household travels from (Travel Legs, Spec 4.3, #201)."""
        return conn.execute(sa.text("SELECT home_city FROM households WHERE id = :id"), {"id": household_id}).scalar()

    def for_link(self, conn: sa.Connection, household_id: uuid.UUID) -> dict | None:
        """What a Magic Link may show of its own Household (Spec 4.3): its name, Preferred Language and
        its Guests' names and Age Groups, nothing staff wrote. None unless it is accepted and not removed."""
        return self.for_links(conn, [household_id]).get(household_id)

    def for_links(self, conn: sa.Connection, household_ids: list) -> dict[uuid.UUID, dict]:
        """`for_link` for many Households at once, in the same number of queries; those it would answer
        None for are left out."""
        found = {
            row.id: {"name": row.name, "preferred_language": row.preferred_language, "guests": []}
            for row in conn.execute(
                sa.text(
                    "SELECT id, name, preferred_language FROM households"
                    " WHERE id = ANY(:ids) AND removed_at IS NULL AND planning_status = 'accepted'"
                ),
                {"ids": list(household_ids)},
            )
        }
        if not found:
            return found
        guests = conn.execute(
            sa.text(
                "SELECT household_id, id, name, birth_date, stated_age, minor_age_erased FROM guests"
                " WHERE household_id = ANY(:ids) AND removed_at IS NULL ORDER BY lower(name), id"
            ),
            {"ids": list(found)},
        ).all()
        edges, reference = self._bands_and_reference(conn)
        for g in guests:
            found[g.household_id]["guests"].append(
                {"id": g.id, "name": g.name, "age_group": age_group(edges, g.birth_date, g.stated_age, reference, g.minor_age_erased)}
            )
        return found

    @staticmethod
    def is_minor(conn: sa.Connection, guest_id: uuid.UUID, now: datetime) -> bool:
        row = conn.execute(
            sa.text("SELECT birth_date, stated_age, minor_age_erased FROM guests WHERE id = :g AND removed_at IS NULL"),
            {"g": guest_id},
        ).one_or_none()
        if row is None:
            return False
        reference = first_ceremony_date(conn, now.astimezone(WEDDING_TZ).date())
        return age_group(planning_settings.bands(conn), row.birth_date, row.stated_age, reference, row.minor_age_erased) != "adult"

    @staticmethod
    def erase_minor_details(conn: sa.Connection, guest_id: uuid.UUID, link_id: uuid.UUID, now: datetime) -> None:
        """A minor's guardian consent was taken back on a link (Spec 4.1, #211): erase their birth date or
        age, Diet, Food and Access Needs, here and from the old and new values of the Household history,
        and add the history entry that says who (the link) and when. They stay a child
        (`minor_age_erased`), so the details need a new consent. The caller holds the Household's row."""
        household_id = conn.execute(sa.text("SELECT household_id FROM guests WHERE id = :g"), {"g": guest_id}).scalar_one()
        conn.execute(
            sa.text(
                "UPDATE guests SET birth_date = NULL, stated_age = NULL, diet = NULL, food_needs = '{}',"
                " access_needs = '{}', minor_age_erased = true, updated_at = :now WHERE id = :g"
            ),
            {"g": guest_id, "now": now},
        )
        for field in MINOR_DETAILS:
            conn.execute(
                sa.text(
                    "UPDATE household_history SET changes = jsonb_set(changes, ARRAY[CAST(:field AS text)],"
                    " '{\"old\": null, \"new\": null}') WHERE guest_id = :g AND jsonb_exists(changes, CAST(:field AS text))"
                ),
                {"g": guest_id, "field": field},
            )
        Households._record(conn, household_id, None, "app", "minor_details_erased", {}, now, guest_id=guest_id, link_id=link_id)

    def _bands_and_reference(self, conn: sa.Connection) -> tuple[dict, date]:
        """The band edges (Spec 1.2's settings, read fresh) and the reference date for Age Groups."""
        return planning_settings.bands(conn), first_ceremony_date(conn, self._today())

    def _check_owner(self, conn: sa.Connection, household_id: uuid.UUID, owner: uuid.UUID | None) -> None:
        """An owning Guest must be a live Guest of this Household, and an adult (minors never own a Contact)."""
        if owner is None:
            return
        found = conn.execute(
            sa.text(
                "SELECT birth_date, stated_age, minor_age_erased FROM guests WHERE id = :g AND household_id = :h AND removed_at IS NULL"
            ),
            {"g": owner, "h": household_id},
        ).one_or_none()
        if found is None:
            raise Invalid({"owner_guest_id": "invalid_owner"})
        edges, reference = self._bands_and_reference(conn)
        if age_group(edges, found.birth_date, found.stated_age, reference, found.minor_age_erased) != "adult":
            raise Invalid({"owner_guest_id": "minor_cannot_own_contact"})

    @staticmethod
    def _link(conn, household_id, actor_id, kind: str, value: dict, apps: list[str], owner, now: datetime, proposer=None) -> uuid.UUID:
        """Link the Contact of this value to the Household: the existing phone or email Contact if
        there is one (gaining `apps`), else a new Contact. `Conflict("already_linked")` if linked."""
        if kind == "postal":
            contact_id = uuid.uuid4()
            conn.execute(
                sa.text(
                    "INSERT INTO contacts (id, kind, address_lines, city, postal_code, country, created_by, created_at)"
                    " VALUES (:id, 'postal', :address_lines, :city, :postal_code, :country, :actor, :now)"
                ),
                {"id": contact_id, "actor": actor_id, "now": now, **value},
            )
        else:
            conn.execute(
                sa.text(
                    "INSERT INTO contacts (id, kind, value, apps, created_by, created_at)"
                    " VALUES (:id, :kind, :value, :apps, :actor, :now)"
                    " ON CONFLICT (kind, value) WHERE kind IN ('phone', 'email') DO NOTHING"
                ),
                {"id": uuid.uuid4(), "kind": kind, "value": value["value"], "apps": apps, "actor": actor_id, "now": now},
            )
            existing = conn.execute(
                sa.text("SELECT id, apps FROM contacts WHERE kind = :kind AND value = :value FOR UPDATE"),
                {"kind": kind, "value": value["value"]},
            ).one()
            contact_id = existing.id
            merged = [a for a in APPS if a in existing.apps or a in apps]
            if merged != list(existing.apps):
                conn.execute(sa.text("UPDATE contacts SET apps = :apps WHERE id = :id"), {"apps": merged, "id": contact_id})
            linked = conn.execute(
                sa.text("SELECT 1 FROM household_contacts WHERE household_id = :h AND contact_id = :c AND removed_at IS NULL"),
                {"h": household_id, "c": contact_id},
            ).first()
            if linked:
                raise Conflict("already_linked")
        conn.execute(
            sa.text(
                "INSERT INTO household_contacts (id, household_id, contact_id, owner_guest_id, created_by, created_at, updated_at,"
                " added_by_proposer) VALUES (:id, :h, :c, :owner, :actor, :now, :now, :proposer)"
            ),
            {"id": uuid.uuid4(), "h": household_id, "c": contact_id, "owner": owner, "actor": actor_id, "now": now, "proposer": proposer},
        )
        return contact_id

    @staticmethod
    def _unlink(conn, link_id, actor_id, now: datetime) -> None:
        conn.execute(
            sa.text("UPDATE household_contacts SET removed_at = :now, removed_by = :actor, updated_at = :now WHERE id = :id"),
            {"id": link_id, "now": now, "actor": actor_id},
        )

    def _insert_guest(self, conn, household_id, actor_id, how, guest: dict, now: datetime, proposer=None) -> uuid.UUID:
        guest_id = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO guests (id, household_id, name, side, diet, food_needs, access_needs, staff_note, birth_date,"
                " stated_age, origin, added_by, details_entered_by, details_entered_how, details_entered_at, created_at, updated_at, added_by_proposer)"
                " VALUES (:id, :household, :name, :side, :diet, :food_needs, :access_needs, :staff_note, :birth_date,"
                " :stated_age, 'staff',"
                " :actor, :actor, :how, :now, :now, :now, :proposer)"
            ),
            {"id": guest_id, "household": household_id, "actor": actor_id, "how": how, "now": now, "proposer": proposer, **guest},
        )
        self._record(conn, household_id, actor_id, how, "guest_added", {k: [None, v] for k, v in guest.items()}, now, guest_id=guest_id)
        return guest_id

    @staticmethod
    @contextmanager
    def history_source(conn: sa.Connection, batch_id: uuid.UUID):
        """Within the block, every history entry written on `conn` also records `import_batch_id` (Bulk Import's
        Apply: "came from Import Batch N"). The marker lives on the connection and is always removed."""
        conn.info[SOURCE_KEY] = str(batch_id)
        try:
            yield
        finally:
            conn.info.pop(SOURCE_KEY, None)

    @staticmethod
    def _record(
        conn, household_id, actor_id, how, action, changes: dict, at: datetime, guest_id=None, contact_id=None, link_id=None
    ) -> None:
        """One Household history entry. `changes` is {field: [old, new]}, stored as {field: {old, new}}.
        `link_id` names the Magic Link that made the change, where no User (`actor_id`) did."""
        stored = {k: {"old": _plain(old), "new": _plain(new)} for k, (old, new) in changes.items()}
        if SOURCE_KEY in conn.info:
            stored["import_batch_id"] = {"old": None, "new": conn.info[SOURCE_KEY]}
        conn.execute(
            sa.text(
                "INSERT INTO household_history (id, household_id, guest_id, contact_id, actor_id, link_id, how, action, changes, at)"
                " VALUES (:id, :household, :guest, :contact, :actor, :link, :how, :action, :changes, :at)"
            ).bindparams(sa.bindparam("changes", type_=JSONB)),
            {
                "id": uuid.uuid4(), "household": household_id, "guest": guest_id, "contact": contact_id,
                "actor": actor_id, "link": link_id, "how": how, "action": action,
                "changes": stored, "at": at,
            },
        )
