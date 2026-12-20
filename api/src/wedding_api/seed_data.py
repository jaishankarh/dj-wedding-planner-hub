"""Invented, fixed identities for the seed wedding. Never real people.

Everything here is pure and deterministic: the same call returns the same names,
ids and emails, in every environment and every run. Nothing here touches a database.

* `staff_roster()` is the contract for Spec 1.1: one stable key and one id (see
  `staff_id`) per staff person, so later seeds refer to people without lookups.
* `build_cast(size)` is the invented wedding's families, Households and Guests;
  `household_details(cast)` adds Spec 2.1's details from a separate random stream.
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


_CHANNELS = ["whatsapp"] * 5 + ["email"] * 2 + ["hand_delivery", "post", "signal", "telegram"]


@dataclass(frozen=True)
class HouseholdDetails:
    name: str  # what the Households screen shows, e.g. "Rao family, Mysuru"
    preferred_language: str
    preferred_channel: str


def household_details(cast: Cast) -> dict[str, HouseholdDetails]:
    """Spec 2.1's details for each seeded Household, by key, from `DETAILS_RANDOM_SEED`.
    Pure and deterministic; the Known Seed Guest's Household is fixed (email, English)."""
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
    return details
