"""Invented, fixed identities for the seed wedding. Never real people.

Everything here is pure and deterministic: the same call returns the same names,
ids and emails, in every environment and every run. Nothing here touches a database.

* `staff_roster()` is the contract for Spec 1.1: one stable key and one id (see
  `staff_id`) per staff person, so later seeds refer to people without lookups.
* `build_cast(size)` is the invented wedding's families, Households and Guests;
  `household_details(cast)` and `household_contacts(cast)` add Spec 2.1's details and
  Contacts from a separate random stream.
  `seed_households.py` writes both into the tables.
* `KNOWN_SEED_STAFF` and `KNOWN_SEED_GUEST` are exported for tests: the log-scrubbing
  test (ADR-021) looks for these people's details and must never find them in a log
  line, and later cross-Household tests start from the known Guest.

Dev emails use the reserved `.invalid` top-level domain, which can never be a real
address. Staging emails are `<mailbox>+<tag>@<mailbox domain>` of the configured
family mailbox, one unique tag per person (`seed_email`).
"""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import date, timedelta

from .contact_normalise import normalise_email, normalise_phone

SEED_NAMESPACE = uuid.UUID("5d0b9a1e-3c52-4b7e-9a57-0d2f6c8e1a40")
DEV_EMAIL_DOMAIN = "seed.invalid"
CAST_RANDOM_SEED = 20271204  # fixed: changing it changes every invented person
# A separate stream for details added after the cast was fixed (Spec 2.1 on), so drawing
# them never shifts an existing name, id or email. Each later detail draws after these.
DETAILS_RANDOM_SEED = 20261220

HOUSEHOLDS_BY_SIZE = {"standard": 50, "large": 400}

KNOWN_SEED_STAFF = {
    "key": "super-admin",
    "name": "Meera Seedwell",
    "email": f"meera.seedwell@{DEV_EMAIL_DOMAIN}",
    "role": "super_admin",
}

KNOWN_SEED_GUEST = {
    "key": "guest-known",
    "name": "Priya Testwani",
    "email": f"priya.testwani@{DEV_EMAIL_DOMAIN}",
    "phone": "+91 90000 00001",
    "address": "12 Invented Lane, Nowhere Nagar, Bengaluru 560000",
}

# The seed wedding's Help Number (Spec 5.1, #273): an invented person and an unused number.
SEED_HELP_NUMBER = {"name": "Seema Helpwell", "phone": "+919000000999"}

# The Super Admin first; later specs extend this list (never reorder or rename).
_STAFF = [
    ("super-admin", KNOWN_SEED_STAFF["name"], "super_admin", True),
    ("admin-1", "Arvind Seedwell", "admin", True),
    ("admin-2", "Lakshmi Testrao", "admin", True),
    ("inviter-1", "Nikhil Fakename", "inviter", True),
    ("inviter-2", "Shruti Pretendia", "inviter", True),
    ("inviter-3", "Rohan Makebelieve", "inviter", True),
    ("coordinator-1", "Divya Samplekar", "coordinator", True),
    ("coordinator-2", "Karthik Mockwal", "coordinator", True),
    ("inviter-deactivated", "Vikram Formerly", "inviter", False),
]


def staff_id(key: str) -> uuid.UUID:
    """Deterministic id for a seeded staff person, so later seeds can refer to them."""
    return uuid.uuid5(SEED_NAMESPACE, f"staff:{key}")


def seed_email(key: str, mailbox: str | None = None) -> str:
    """The email of the seeded person or Guest with this key. Dev (no mailbox) uses the
    reserved never-real domain; staging uses a unique `+tag` of the family mailbox."""
    if key == KNOWN_SEED_STAFF["key"] and mailbox is None:
        return KNOWN_SEED_STAFF["email"]
    if key == KNOWN_SEED_GUEST["key"] and mailbox is None:
        return KNOWN_SEED_GUEST["email"]
    if mailbox is None:
        return f"{key}@{DEV_EMAIL_DOMAIN}"
    local, _, domain = mailbox.partition("@")
    return f"{local}+{key}@{domain}"


def staff_roster(mailbox: str | None = None) -> list[dict]:
    """The staff roster: one person per key, `id`, `name`, `email`, `role`, `active`."""
    return [
        {"key": key, "id": staff_id(key), "name": name, "email": seed_email(key, mailbox), "role": role, "active": active}
        for key, name, role, active in _STAFF
    ]


@dataclass(frozen=True)
class SeedGuest:
    id: uuid.UUID
    key: str
    household_key: str
    name: str
    email: str
    phone: str
    address: str
    side: str  # "groom" | "bride"
    preferred_language: str  # "en" | "kn" | "ta" | "hi"


@dataclass(frozen=True)
class SeedHousehold:
    id: uuid.UUID
    key: str
    family_name: str
    side: str
    city: str
    guests: tuple[SeedGuest, ...]


@dataclass(frozen=True)
class Cast:
    size: str
    households: tuple[SeedHousehold, ...]


_FAMILIES = [
    "Aiyar", "Bhat", "Chandran", "Desai", "Gowda", "Hegde", "Iyengar", "Joshi", "Kamath", "Menon",
    "Naidu", "Pillai", "Rao", "Shetty", "Varma", "Nair", "Reddy", "Kulkarni", "Sharma", "Mehta",
]
_FIRST = [
    "Anand", "Bhavna", "Chitra", "Deepak", "Esha", "Farhan", "Gita", "Harish", "Indu", "Jayant",
    "Kiran", "Latha", "Mohan", "Nandini", "Omkar", "Padma", "Qadir", "Revathi", "Suresh", "Tara",
    "Uday", "Vani", "Waman", "Yamini", "Zoya",
]
_CITIES = ["Bengaluru", "Chennai", "Mysuru", "Hyderabad", "Mumbai", "Delhi", "Pune", "Kochi", "Coimbatore"]
_LANGUAGES = ["en"] * 4 + ["kn"] * 3 + ["ta"] * 2 + ["hi"] * 2
_RELATIONS = ["Seed Cousin", "Seed Uncle", "Seed Aunt", "Seed Friend", "Seed Elder"]


def build_cast(size: str = "standard", mailbox: str | None = None) -> Cast:
    """The invented wedding's Households and Guests. Pure and deterministic."""
    if size not in HOUSEHOLDS_BY_SIZE:
        raise ValueError(f"unknown seed size {size!r}")
    rng = random.Random(CAST_RANDOM_SEED)
    households = []
    for n in range(HOUSEHOLDS_BY_SIZE[size]):
        hkey = f"household-{n + 1:03d}"
        side = "groom" if rng.random() < 0.55 else "bride"
        city = rng.choice(_CITIES)
        family = rng.choice(_FAMILIES)
        language = rng.choice(_LANGUAGES)
        guests = []
        for g in range(rng.randint(1, 5)):
            gkey = f"guest-{n + 1:03d}-{g + 1}"
            known = n == 0 and g == 0
            if known:
                gkey = KNOWN_SEED_GUEST["key"]
                name, phone, address = (KNOWN_SEED_GUEST[k] for k in ("name", "phone", "address"))
                family, side, city, language = "Testwani", "groom", "Bengaluru", "en"
            else:
                name = f"{rng.choice(_FIRST)} {family} (seed {n + 1}-{g + 1})"
                phone = f"+91 90{n + 1:03d} {g + 1:05d}"
                address = f"{n + 1} Invented Street, {city}"
            guests.append(
                SeedGuest(
                    id=uuid.uuid5(SEED_NAMESPACE, f"guest:{gkey}"),
                    key=gkey,
                    household_key=hkey,
                    name=name,
                    email=seed_email(gkey, mailbox),
                    phone=phone,
                    address=address,
                    side=side,
                    preferred_language=language,
                )
            )
        households.append(
            SeedHousehold(
                id=uuid.uuid5(SEED_NAMESPACE, f"household:{hkey}"),
                key=hkey,
                family_name=family,
                side=side,
                city=city,
                guests=tuple(guests),
            )
        )
    return Cast(size=size, households=tuple(households))


DEFAULT_SIZE_CAP = 8  # the Household Size Cap a fresh install starts with (migration 0006)


def full_household_guests(cast: Cast) -> tuple[SeedGuest, ...]:
    """Spec 2.1 #141: the extra Guests that fill the cast's last Household to exactly the default Size Cap,
    so the seed has one Household at the cap. No random draws and not part of `Cast`, so nothing drawn
    before or after moves; `seed_households` writes them with no details (no Diet, no age)."""
    household = cast.households[-1]
    first = household.guests[0]
    return tuple(
        SeedGuest(
            id=uuid.uuid5(SEED_NAMESPACE, f"guest:full-{household.key}-{n}"),
            key=f"full-{household.key}-{n}",
            household_key=household.key,
            name=f"Seed {household.family_name} (seed full-{n})",
            email=seed_email(f"full-{household.key}-{n}", None),
            phone=first.phone,
            address=first.address,
            side=household.side,
            preferred_language=first.preferred_language,
        )
        for n in range(len(household.guests) + 1, DEFAULT_SIZE_CAP + 1)
    )


APPS = ("whatsapp", "signal", "telegram")
_CHANNELS = ["whatsapp"] * 5 + ["email"] * 2 + ["hand_delivery", "post", "signal", "telegram"]


@dataclass(frozen=True)
class HouseholdDetails:
    name: str  # what the Households screen shows, e.g. "Rao family, Mysuru"
    preferred_language: str
    preferred_channel: str


# Who the Seed Wedding's Households are accepted under (Spec 2.2, #126): several staff, so reach and
# Circles can be tried. Never reorder: the Known Seed Guest's Household is `inviter-1`'s.
_PROPOSER_CYCLE = ("admin-1", "inviter-2", "admin-2", "inviter-1", "inviter-3", "super-admin", "inviter-2")


def household_proposers(cast: Cast) -> dict[str, str]:
    """Household key -> the roster key of its Proposer. Pure: the first (the Known Seed Guest's) is
    `inviter-1`'s; the rest cycle through Admins, Inviters and the Super Admin."""
    out = {}
    for n, household in enumerate(cast.households):
        out[household.key] = "inviter-1" if n == 0 else _PROPOSER_CYCLE[(n - 1) % len(_PROPOSER_CYCLE)]
    return out


def household_details(cast: Cast) -> dict[str, HouseholdDetails]:
    """Spec 2.1's details for each seeded Household, by key, from `DETAILS_RANDOM_SEED`.
    Pure and deterministic; the Known Seed Guest's Household is fixed (email, English)."""
    return _details_stream(cast)[0]


@dataclass(frozen=True)
class SeedContact:
    id: uuid.UUID
    kind: str  # "phone" | "email" | "postal"
    value: str | None  # E.164 phone or lower-case email; None for postal
    apps: tuple[str, ...]
    address_lines: str | None
    city: str | None
    postal_code: str | None  # a 6-digit PIN in India; free-form (or none) abroad
    country: str | None  # ISO 3166-1 alpha-2 for postal; None otherwise
    owner_guest_id: uuid.UUID | None  # None: the Household's


def household_contacts(cast: Cast) -> dict[str, tuple[SeedContact, ...]]:
    """Spec 2.1 #136's Contacts for each seeded Household, by key: every Household has its first
    Guest's phone, some an email and a postal address, a few lack the Contact their Preferred
    Channel needs (the warning), and the second Household's phone is also the third's (a shared
    Contact). The Known Seed Guest owns their phone and email; their address is the Household's.
    Drawn from the same stream as `household_details`, after it, so the details never move. One
    Household (never the Known Seed Guest's, never one on Post/Courier) also has a postal address
    abroad, drawn after every Guest detail."""
    return _details_stream(cast)[1]


def home_locations(cast: Cast) -> dict[str, tuple[float, float]]:
    """Home locations (lat, lng) by Household key: the Known Seed Guest's Household and about a
    quarter of the others, near their home city's centre (invented points, not anyone's home).
    Drawn last, after the address abroad, so nothing earlier moves."""
    return _details_stream(cast)[3]


@dataclass(frozen=True)
class SeedGuestDetails:
    diet: str | None  # None: not answered
    food_needs: tuple[str, ...]
    access_needs: tuple[str, ...]
    staff_note: str | None


_DIETS = [None] * 3 + ["veg"] * 4 + ["non_veg"] * 3 + ["jain"]
_FOOD_NEEDS = ("no_sugar", "low_salt", "satvik", "vegan")
_ACCESS_NEEDS = ("wheelchair", "no_stairs", "walking_help")
_STAFF_NOTES = ["Travels with a helper", "Prefers lower berth", "Arrives a day early", "Needs a ground-floor room"]


@dataclass(frozen=True)
class SeedGuestAge:
    birth_date: date | None  # at most one of the two; neither: an Adult
    stated_age: int | None


def guest_ages(cast: Cast) -> dict[uuid.UUID, SeedGuestAge]:
    """Spec 2.1 #140's birth date or age for each seeded Guest, by Guest id: minors of every Age Group
    (under the default bands), adults with an age or a birth date, and some with neither. A Contact's
    owner and each Household's first Guest are always adults. Birth dates are fixed from
    `AGES_ANCHOR`, never from today, so every seed writes the same rows. Drawn from the same stream
    after the Home locations, so nothing earlier moves."""
    return _details_stream(cast)[4]


AGES_ANCHOR = date(2026, 12, 20)
_MINOR_AGES = {"infant": (0, 4), "child": (5, 12), "teen": (13, 17)}


def guest_details(cast: Cast) -> dict[uuid.UUID, SeedGuestDetails]:
    """Spec 2.1 #138's details for each seeded Guest, by Guest id: a Diet mix (some not answered),
    some Food and Access Needs and a few practical Staff Notes. Drawn from the same stream as the
    Contacts, after them, so no earlier detail moves."""
    return _details_stream(cast)[2]


# Invented addresses abroad (lines, city, postal code or None, ISO country).
_ABROAD = [
    ("Flat 4, 27 Invented Road", "London", "E1 6AN", "GB"),
    ("88 Invented Avenue, Apt 5B", "Edison", "08817", "US"),
    ("Villa 12, Invented Street 4", "Dubai", None, "AE"),
    ("14 Invented Crescent", "Singapore", "238859", "SG"),
]
_CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946), "Chennai": (13.0827, 80.2707), "Mysuru": (12.2958, 76.6394),
    "Hyderabad": (17.385, 78.4867), "Mumbai": (19.076, 72.8777), "Delhi": (28.6139, 77.209),
    "Pune": (18.5204, 73.8567), "Kochi": (9.9312, 76.2673), "Coimbatore": (11.0168, 76.9558),
}


def _cover_every_age_group(cast: Cast, ages: dict, owners: set) -> None:
    """A small cast might leave an Age Group out by chance: give the first free Guests the missing ones."""
    def group(a: SeedGuestAge) -> str | None:
        years = a.stated_age if a.stated_age is not None else (
            None if a.birth_date is None else (AGES_ANCHOR - a.birth_date).days // 365
        )
        return None if years is None else next((k for k, (lo, hi) in _MINOR_AGES.items() if lo <= years <= hi), "adult")

    present = {group(a) for a in ages.values()}
    free = [g for h in cast.households for g in h.guests[1:] if g.id not in owners and group(ages[g.id]) in (None, "adult")]
    for want, guest in zip([k for k in _MINOR_AGES if k not in present], free):
        ages[guest.id] = SeedGuestAge(None, _MINOR_AGES[want][0] + 1 if want != "infant" else 2)


def _adult(age: SeedGuestAge) -> bool:
    if age.birth_date:
        return AGES_ANCHOR.year - age.birth_date.year > 18
    return age.stated_age is None or age.stated_age >= 18


def _member_household(cast: Cast, contacts, ages) -> SeedHousehold | None:
    """The Household whose Guests have their own email (spec #383): the first after the first three with
    a family email and, after the first Guest, two adults."""
    for household in cast.households[3:-1]:
        adults = [g for g in household.guests[1:] if _adult(ages[g.id])]
        if len(adults) >= 2 and any(c.kind == "email" and c.owner_guest_id is None for c in contacts[household.key]):
            return household
    return None


def _give_members_their_own_email(cast: Cast, contacts, ages) -> None:
    """Spec #383: beside its family address, two adults of one Household own an email. No random draws."""
    household = _member_household(cast, contacts, ages)
    if household is None:
        return
    for guest in [g for g in household.guests[1:] if _adult(ages[g.id])][:2]:
        value = normalise_email(guest.email)
        contacts[household.key] = (
            *contacts[household.key],
            SeedContact(uuid.uuid5(SEED_NAMESPACE, f"contact:email:{value}"), "email", value, (), None, None, None, None, guest.id),
        )


def member_email_contact_ids(cast: Cast) -> set[uuid.UUID]:
    """The Guests' own emails in that Household, which were added after every earlier Contact was drawn."""
    household = member_email_household(cast)
    if household is None:
        return set()
    return {c.id for c in household_contacts(cast)[household.key] if c.kind == "email" and c.owner_guest_id}


def member_email_household(cast: Cast) -> SeedHousehold | None:
    """That Household, for the seed steps and tests."""
    _, contacts, _, _, ages = _details_stream(cast)
    return _member_household(cast, contacts, ages)


def _phone_contact(phone: str, apps, owner) -> SeedContact:
    value = normalise_phone(phone)
    return SeedContact(uuid.uuid5(SEED_NAMESPACE, f"contact:phone:{value}"), "phone", value, tuple(apps), None, None, None, None, owner)


def _details_stream(cast: Cast):
    rng = random.Random(DETAILS_RANDOM_SEED)
    details = {}
    for household in cast.households:
        channel = rng.choice(_CHANNELS)
        if any(g.key == KNOWN_SEED_GUEST["key"] for g in household.guests):
            channel = "email"
        details[household.key] = HouseholdDetails(
            name=f"{household.family_name} family, {household.city}",
            preferred_language=household.guests[0].preferred_language,
            preferred_channel=channel,
        )
    # Contacts (#136): drawn after every detail above. Later details draw after these.
    contacts: dict[str, tuple[SeedContact, ...]] = {}
    for n, household in enumerate(cast.households):
        first = household.guests[0]
        channel = details[household.key].preferred_channel
        known = first.key == KNOWN_SEED_GUEST["key"]
        unreachable = rng.random() < 0.08 and not known
        extra_app = rng.choice(["signal", "telegram"])
        apps = {"whatsapp"} if rng.random() < 0.85 else set()
        if rng.random() < 0.3:
            apps.add(extra_app)
        if channel in APPS:
            apps.add(channel)
            if unreachable:
                apps.discard(channel)
        wants_email = channel == "email" or rng.random() < 0.4
        wants_postal = channel == "post" or rng.random() < 0.3
        pin = f"{rng.randint(1, 8)}{rng.randint(0, 99999):05d}"
        if known:
            apps, wants_email, wants_postal = {"whatsapp"}, True, True
        if unreachable and channel == "email":
            wants_email = False
        if unreachable and channel == "post":
            wants_postal = False
        owner = first.id if known else None
        found = [_phone_contact(first.phone, [a for a in APPS if a in apps], owner)]
        if wants_email:
            value = normalise_email(first.email)
            found.append(SeedContact(uuid.uuid5(SEED_NAMESPACE, f"contact:email:{value}"), "email", value, (), None, None, None, None, owner))
        if wants_postal:
            if known:
                lines, city, pin = "12 Invented Lane, Nowhere Nagar", "Bengaluru", "560000"
            else:
                lines, city = first.address.rsplit(", ", 1)[0], household.city
            found.append(SeedContact(uuid.uuid5(SEED_NAMESPACE, f"contact:postal:{household.key}"), "postal", None, (), lines, city, pin, "IN", None))
        contacts[household.key] = tuple(found)
    if len(cast.households) >= 3:  # the second Household's number also reaches the third (a son handling both)
        second, third = cast.households[1].key, cast.households[2].key
        shared = contacts[second][0]
        contacts[third] = (*contacts[third], SeedContact(shared.id, "phone", shared.value, shared.apps, None, None, None, None, None))
    # Guest details (#138): drawn after every Contact above. Later details draw after these.
    guests: dict[uuid.UUID, SeedGuestDetails] = {}
    for household in cast.households:
        for g in household.guests:
            diet = rng.choice(_DIETS)
            food = tuple(n for n in _FOOD_NEEDS if rng.random() < 0.08)
            access = tuple(n for n in _ACCESS_NEEDS if rng.random() < 0.05)
            note = rng.choice(_STAFF_NOTES) if rng.random() < 0.06 else None
            guests[g.id] = SeedGuestDetails(diet, food, access, note)
    # A postal address abroad (builder, 2026-12-20): drawn after every Guest detail above.
    if len(cast.households) >= 2:
        candidates = [h for h in cast.households[1:] if details[h.key].preferred_channel != "post"]
        household = rng.choice(candidates)
        lines, city, code, country = rng.choice(_ABROAD)
        abroad = SeedContact(
            uuid.uuid5(SEED_NAMESPACE, f"contact:postal-abroad:{household.key}"), "postal", None, (), lines, city, code, country, None
        )
        contacts[household.key] = (*contacts[household.key], abroad)
    # Home locations (builder, 2026-12-20): drawn after the address abroad. Later details draw after these.
    locations: dict[str, tuple[float, float]] = {}
    for household in cast.households:
        known = any(g.key == KNOWN_SEED_GUEST["key"] for g in household.guests)
        lat, lng = _CITY_CENTRES[household.city]
        north, east = rng.uniform(-0.04, 0.04), rng.uniform(-0.04, 0.04)
        if known or rng.random() < 0.25:
            locations[household.key] = (round(lat + north, 6), round(lng + east, 6))
    # Birth dates and ages (#140): drawn after the Home locations. Later details draw after these.
    owners = {c.owner_guest_id for found in contacts.values() for c in found if c.owner_guest_id}
    ages: dict[uuid.UUID, SeedGuestAge] = {}
    for household in cast.households:
        for n, g in enumerate(household.guests):
            kind, pick, by_date = rng.random(), rng.choice(list(_MINOR_AGES)), rng.random() < 0.5
            years, days = rng.randint(0, 100), rng.randint(0, 364)
            if n == 0 or g.id in owners:
                kind = 0.9  # an adult, with or without an age
            if kind < 0.15:
                low, high = _MINOR_AGES[pick]
                years = low + years % (high - low + 1)
            elif kind < 0.55:
                years = 18 + years % 63
            else:
                ages[g.id] = SeedGuestAge(None, None)
                continue
            born = AGES_ANCHOR.replace(year=AGES_ANCHOR.year - years) - timedelta(days=days if years else days % 100)
            ages[g.id] = SeedGuestAge(born, None) if by_date else SeedGuestAge(None, years)
    _cover_every_age_group(cast, ages, owners)
    _give_members_their_own_email(cast, contacts, ages)
    return details, contacts, guests, locations, ages
