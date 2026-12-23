"""The normalizer (Spec 2.3): one mapped row of strings in, clean values and field-level errors out.

Pure: no database, no clock of its own (`today` is passed in), never raises on bad input. Phones, emails
(a proposer's staff email too) and postal addresses go through the one shared `contact_normalise` (so the
same number is the same Contact however it was typed); choices (Side, Preferred Channel, Preferred Language, Diet, Food Needs,
Access Needs, status) are read through synonym tables; a value that can't be accepted becomes an error
`(field, code)` that never carries the value. Blank means "not given" and takes Spec 2.1's default.

Lists in one cell (Food Needs, Access Needs) are separated by commas, semicolons or slashes. Birth
dates are ISO (2010-03-15) or day/month/year with a four-digit year (15/03/2010, `-` and `.` too); an
age is whole years. `ALLOWED` lists the values an unknown choice is told about.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from .contact_normalise import InvalidContact, normalise_email, normalise_phone, normalise_postal
from .households import (
    ACCESS_NEEDS, AGE_MAX, CHANNELS, DIETS, FOOD_NEEDS, LANGUAGES,
)
from .import_mapper import ImportField

NAME_MAX = 200

_SIDES = {
    "bride": "bride", "bride's side": "bride", "brides side": "bride", "bride side": "bride", "bride's": "bride",
    "groom": "groom", "groom's side": "groom", "grooms side": "groom", "groom side": "groom", "groom's": "groom",
}
_CHANNELS = {
    "email": "email", "e-mail": "email", "whatsapp": "whatsapp", "whats app": "whatsapp", "wa": "whatsapp",
    "signal": "signal", "telegram": "telegram", "hand delivery": "hand_delivery", "hand_delivery": "hand_delivery",
    "hand": "hand_delivery", "by hand": "hand_delivery", "in person": "hand_delivery", "post": "post", "postal": "post",
    "by post": "post", "letter": "post", "courier": "post",
}
_LANGUAGES = {
    "en": "en", "english": "en", "kn": "kn", "kannada": "kn", "ta": "ta", "tamil": "ta", "hi": "hi", "hindi": "hi",
}
_DIETS = {
    "veg": "veg", "vegetarian": "veg", "v": "veg", "pure veg": "veg",
    "non veg": "non_veg", "non-veg": "non_veg", "nonveg": "non_veg", "non vegetarian": "non_veg",
    "non-vegetarian": "non_veg", "nv": "non_veg", "non_veg": "non_veg",
    "jain": "jain",
}
_FOOD_NEEDS = {
    "no sugar": "no_sugar", "no_sugar": "no_sugar", "sugar free": "no_sugar", "sugar-free": "no_sugar", "no sweets": "no_sugar",
    "low salt": "low_salt", "low_salt": "low_salt", "low-salt": "low_salt", "less salt": "low_salt",
    "satvik": "satvik", "sattvic": "satvik", "satvic": "satvik", "sattvik": "satvik",
    "vegan": "vegan",
}
_ACCESS_NEEDS = {
    "wheelchair": "wheelchair", "wheel chair": "wheelchair", "wheelchair access": "wheelchair",
    "no stairs": "no_stairs", "no_stairs": "no_stairs", "no steps": "no_stairs", "avoid stairs": "no_stairs",
    "ground floor": "no_stairs", "lift only": "no_stairs",
    "walking help": "walking_help", "walking_help": "walking_help", "walking aid": "walking_help",
    "walking stick": "walking_help", "needs walking help": "walking_help", "help walking": "walking_help",
}
_STATUSES = {
    "proposed": "proposed", "propose": "proposed", "pending": "proposed", "waiting": "proposed", "new": "proposed",
    "accepted": "accepted", "accept": "accepted", "approved": "accepted", "confirmed": "accepted",
}
ALLOWED = {
    "invalid_status": ["proposed", "accepted"],
    "invalid_channel": list(CHANNELS), "invalid_language": list(LANGUAGES), "invalid_diet": list(DIETS),
    "invalid_food_needs": list(FOOD_NEEDS), "invalid_access_needs": list(ACCESS_NEEDS),
}

_ISO_DATE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DMY_DATE = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$")
_LIST_SPLIT = re.compile(r"[,;/]")
_POSTAL_FIELDS = {"address_lines": "address", "city": "city", "postal_code": "postal_code", "country": "country"}


@dataclass
class NormalRow:
    household_name: str = ""
    guest_name: str = ""
    side: str | None = None
    phones: list[tuple[str, str]] = field(default_factory=list)  # (column field, E.164)
    emails: list[tuple[str, str]] = field(default_factory=list)
    postal: dict | None = None
    preferred_channel: str | None = None
    preferred_language: str | None = None
    diet: str | None = None
    food_needs: list[str] = field(default_factory=list)
    access_needs: list[str] = field(default_factory=list)
    birth_date: date | None = None
    stated_age: int | None = None
    proposer: str | None = None  # a staff email, lower-cased; who it is, and whether they may propose, is the planner's
    status: str | None = None  # "proposed" or "accepted"
    errors: list[tuple[str, str]] = field(default_factory=list)  # (field, code)


def clean_name(value: str) -> str:
    return " ".join(value.split())


def name_key(value: str) -> str:
    """Names match ignoring capitals and extra spaces."""
    return clean_name(value).casefold()


def _key(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def _choice(cell: str, table: dict, key: str, code: str, row: NormalRow) -> str | None:
    cell = _key(cell)
    if not cell:
        return None
    found = table.get(cell)
    if found is None:
        row.errors.append((key, code))
    return found


def _choices(cell: str, table: dict, key: str, code: str, row: NormalRow) -> list[str]:
    found: set[str] = set()
    for part in _LIST_SPLIT.split(cell):
        part = _key(part)
        if not part:
            continue
        if part in table:
            found.add(table[part])
        else:
            row.errors.append((key, code))
            return []
    return _in_order(found, table)


def _in_order(found: set[str], table: dict) -> list[str]:
    order: list[str] = []
    for value in table.values():
        if value in found and value not in order:
            order.append(value)
    return order


def _birth_date(cell: str, today: date) -> tuple[date | None, str | None]:
    cell = cell.strip()
    iso, dmy = _ISO_DATE.match(cell), _DMY_DATE.match(cell)
    try:
        if iso:
            born = date(int(iso[1]), int(iso[2]), int(iso[3]))
        elif dmy:
            born = date(int(dmy[3]), int(dmy[2]), int(dmy[1]))
        else:
            return None, "invalid_birth_date"
    except ValueError:
        return None, "invalid_birth_date"
    if born > today:
        return None, "birth_date_in_future"
    try:
        oldest = today.replace(year=today.year - AGE_MAX)
    except ValueError:
        oldest = today.replace(year=today.year - AGE_MAX, day=28)
    if born < oldest:
        return None, "birth_date_too_old"
    return born, None


def normalise_row(raw: dict[ImportField, str], today: date | None = None, may_enter_ages: bool = True) -> NormalRow:
    today = today or date.today()
    cell = lambda f: raw.get(f, "").strip()  # noqa: E731
    row = NormalRow(household_name=clean_name(cell(ImportField.HOUSEHOLD_NAME)), guest_name=clean_name(cell(ImportField.GUEST_NAME)))
    for key, value in (("household_name", row.household_name), ("guest_name", row.guest_name)):
        if not value:
            row.errors.append((key, "required"))
        elif len(value) > NAME_MAX:
            row.errors.append((key, "too_long"))
    side = _key(cell(ImportField.SIDE))
    if side:
        row.side = _SIDES.get(side)
        if row.side is None:
            row.errors.append(("side", "invalid_side"))
    for target, reader, columns, code in (
        (row.phones, normalise_phone, (ImportField.PHONE, ImportField.PHONE_2, ImportField.PHONE_3), "invalid_phone"),
        (row.emails, normalise_email, (ImportField.EMAIL, ImportField.EMAIL_2), "invalid_email"),
    ):
        for column in columns:
            if cell(column):
                try:
                    target.append((column.value, reader(cell(column))))
                except InvalidContact:
                    row.errors.append((column.value, code))
    _postal(row, cell)
    row.preferred_channel = _choice(cell(ImportField.PREFERRED_CHANNEL), _CHANNELS, "preferred_channel", "invalid_channel", row)
    row.preferred_language = _choice(cell(ImportField.PREFERRED_LANGUAGE), _LANGUAGES, "preferred_language", "invalid_language", row)
    row.diet = _choice(cell(ImportField.DIET), _DIETS, "diet", "invalid_diet", row)
    row.food_needs = _choices(cell(ImportField.FOOD_NEEDS), _FOOD_NEEDS, "food_needs", "invalid_food_needs", row)
    row.access_needs = _choices(cell(ImportField.ACCESS_NEEDS), _ACCESS_NEEDS, "access_needs", "invalid_access_needs", row)
    _ages(row, cell(ImportField.BIRTH_DATE), cell(ImportField.AGE), today, may_enter_ages)
    if cell(ImportField.PROPOSER):
        try:
            row.proposer = normalise_email(cell(ImportField.PROPOSER))
        except InvalidContact:
            row.errors.append(("proposer", "invalid_email"))
    row.status = _choice(cell(ImportField.STATUS), _STATUSES, "status", "invalid_status", row)
    return row


def _postal(row: NormalRow, cell) -> None:
    parts = {f: cell(f) for f in (ImportField.ADDRESS, ImportField.CITY, ImportField.POSTAL_CODE, ImportField.COUNTRY)}
    if not any(parts.values()):
        return
    country = parts[ImportField.COUNTRY]
    if country.casefold() == "india":
        country = "IN"
    try:
        row.postal = normalise_postal(
            parts[ImportField.ADDRESS], parts[ImportField.CITY], parts[ImportField.POSTAL_CODE] or None, country or None
        )
    except InvalidContact as exc:
        for key, code in exc.fields.items():
            row.errors.append((_POSTAL_FIELDS[key], code))


def _ages(row: NormalRow, born: str, age: str, today: date, may_enter: bool) -> None:
    if not born and not age:
        return
    if not may_enter:  # a birth date or an age is only entered by someone holding Enter RSVPs (Spec 2.1)
        row.errors.append(("birth_date" if born else "age", "needs_enter_rsvps"))
        return
    if born and age:
        row.errors.append(("age", "age_and_birth_date"))
        return
    if born:
        row.birth_date, code = _birth_date(born, today)
        if code:
            row.errors.append(("birth_date", code))
    elif age.isascii() and age.isdigit() and int(age) <= AGE_MAX:
        row.stated_age = int(age)
    else:
        row.errors.append(("age", "invalid_age"))
