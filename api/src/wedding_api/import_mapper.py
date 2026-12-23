"""The column mapper (Spec 2.3): which sheet column means which import field.

The field list is a closed enumeration, so nothing can be mapped to anything else: there is no
Health Note field and a column that isn't mapped is dropped and never stored (ADR-006, ADR-023). A
test asserts the list holds nothing health-related, and a heading that is about health is never
suggested a field even if a synonym would match it.

A **mapping** is `{ImportField: column index}`; the rest of the pipeline only sees that. Adding a
field is: a member of `ImportField`, its template heading in `TEMPLATE_HEADINGS`, its label in
`LABELS` and its English heading synonyms in `SYNONYMS` (synonyms for fields that don't exist yet are
already listed and ignored until the member is added). Required fields: `REQUIRED`.

    suggest_mapping(headings)               -> {field: index} from the headings' English synonyms
    check_mapping(raw, n_columns)           -> {field: index}, or `InvalidMapping({key: code})`
    apply_mapping(row, mapping)             -> {field: cell} for every field, "" where unmapped
    headings_key(headings)                  -> the key a remembered mapping is stored under
    mapping_to_headings / headings_to_mapping  convert between `{field: index}` and `{field: heading}`
"""

from __future__ import annotations

import hashlib
import re
from enum import Enum


class ImportField(str, Enum):
    HOUSEHOLD_NAME = "household_name"
    GUEST_NAME = "guest_name"
    SIDE = "side"
    PHONE = "phone"
    EMAIL = "email"
    PHONE_2 = "phone_2"
    PHONE_3 = "phone_3"
    EMAIL_2 = "email_2"
    ADDRESS = "address"
    CITY = "city"
    POSTAL_CODE = "postal_code"
    COUNTRY = "country"
    PREFERRED_CHANNEL = "preferred_channel"
    PREFERRED_LANGUAGE = "preferred_language"
    DIET = "diet"
    FOOD_NEEDS = "food_needs"
    ACCESS_NEEDS = "access_needs"
    BIRTH_DATE = "birth_date"
    AGE = "age"
    PROPOSER = "proposer"
    STATUS = "status"


TEMPLATE_HEADINGS = (
    "Household name", "Guest name", "Side", "phone", "email",
    "phone 2", "phone 3", "email 2", "address", "city", "postal code", "country",
    "preferred channel", "preferred language", "diet", "food needs", "access needs", "birth date", "age",
    "proposer", "status",
)
LABELS = dict(zip(ImportField, TEMPLATE_HEADINGS, strict=True))
REQUIRED = (ImportField.HOUSEHOLD_NAME, ImportField.GUEST_NAME, ImportField.PROPOSER)

# English heading synonyms, matched whole after `_normal` (lower case, punctuation as single spaces).
# Keys are field names so a field added later by another ticket picks its synonyms up.
SYNONYMS: dict[str, tuple[str, ...]] = {
    "household_name": (
        "household name", "household", "family name", "family", "family group", "household or family",
        "family head", "head of family", "head of household",
    ),
    "guest_name": (
        "guest name", "guest", "name", "full name", "person", "person name", "member", "family member", "member name",
        "invitee", "invitee name", "attendee", "name of guest",
    ),
    "side": ("side", "side of family", "bride groom", "bride or groom", "groom bride", "bride side groom side", "whose side", "from side"),
    "phone": (
        "phone", "phone number", "phone no", "phone 1", "phone1", "mobile", "mobile number", "mobile no", "mobile 1", "mobile1",
        "contact number", "contact no", "cell", "cell phone", "telephone", "tel", "whatsapp", "whatsapp number", "ph", "ph no",
    ),
    "phone_2": ("phone 2", "phone2", "mobile 2", "mobile2", "alternate phone", "alternate mobile", "alt phone", "alt mobile", "other phone", "second phone", "secondary phone"),
    "phone_3": ("phone 3", "phone3", "mobile 3", "mobile3", "third phone"),
    "email": ("email", "e mail", "email address", "email id", "mail", "email 1", "email1", "mail id", "e mail id", "e mail address"),
    "email_2": ("email 2", "email2", "alternate email", "alt email", "other email", "second email", "secondary email"),
    "address": ("address", "postal address", "mailing address", "home address", "residence", "full address"),
    "city": ("city", "town", "city town", "place"),
    "postal_code": ("postal code", "pin", "pin code", "pincode", "zip", "zip code", "postcode"),
    "country": ("country", "nation"),
    "preferred_channel": ("channel", "preferred channel", "contact method", "preferred contact", "how to contact", "contact via"),
    "preferred_language": ("language", "preferred language", "mother tongue", "speaks"),
    "diet": ("diet", "dietary", "dietary preference", "food preference", "veg non veg", "veg or non veg", "veg nonveg", "food type", "food"),
    "food_needs": ("food needs", "dietary needs", "food restrictions", "dietary restrictions", "food requirements"),
    "access_needs": ("access needs", "accessibility", "accessibility needs", "mobility", "mobility needs", "special assistance", "assistance"),
    "birth_date": ("birth date", "date of birth", "dob", "birthday", "born", "birthdate"),
    "age": ("age", "age years", "age in years"),
    "proposer": (
        "proposer", "proposer email", "proposed by", "proposer s email", "inviter", "inviter email", "invited by", "added by",
        "suggested by", "nominated by",
    ),
    "status": ("status", "planning status", "proposal status", "accepted or proposed", "proposed or accepted"),
}
# Whole words that mark a heading as health information: never suggested, whatever else matches.
_HEALTH = re.compile(r"\b(health\w*|medical\w*|medic\w*|medicine\w*|illness\w*|disease\w*|disorder\w*|condition\w*|allerg\w*|diabet\w*|surgery|doctor|disabilit\w*|pregnan\w*|clinical)\b")


class InvalidMapping(Exception):
    def __init__(self, fields: dict[str, str]):
        super().__init__("invalid_mapping")
        self.fields = fields


def _normal(heading: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", heading.casefold()).split())


_BY_SYNONYM: dict[str, ImportField] = {}
for _field in ImportField:
    for _word in (*SYNONYMS.get(_field.value, ()), _normal(LABELS.get(_field, _field.value))):
        _BY_SYNONYM.setdefault(_normal(_word), _field)


def is_health_heading(heading: str) -> bool:
    """True for a heading about health: never suggested a field, and its cells are never echoed back as a sample."""
    return bool(_HEALTH.search(_normal(heading)))


def field_list() -> list[dict]:
    """What the mapping screen offers: key, label, required."""
    return [{"key": f.value, "label": LABELS.get(f, f.value), "required": f in REQUIRED} for f in ImportField]


def template_csv() -> str:
    return ",".join(TEMPLATE_HEADINGS) + "\r\n"


def suggest_mapping(headings: list[str]) -> dict[ImportField, int]:
    """Each field goes to the first column whose heading is one of its synonyms; each column is used once."""
    found: dict[ImportField, int] = {}
    for index, heading in enumerate(headings):
        words = _normal(heading)
        if not words or is_health_heading(heading):
            continue
        field = _BY_SYNONYM.get(words)
        if field is not None and field not in found:
            found[field] = index
    return found


def is_template(headings: list[str]) -> bool:
    """True when every heading is exactly a template heading, once each, with the required fields present."""
    return len(set(headings)) == len(headings) and set(headings) <= set(TEMPLATE_HEADINGS) and all(LABELS[f] in headings for f in REQUIRED)


def check_mapping(raw: object, n_columns: int) -> dict[ImportField, int]:
    """Validate a mapping from a request: `{field key: column index}`. Raises `InvalidMapping({key: code})`."""
    if not isinstance(raw, dict):
        raise InvalidMapping({"mapping": "invalid"})
    problems: dict[str, str] = {}
    mapping: dict[ImportField, int] = {}
    by_value = {f.value: f for f in ImportField}
    for key, index in raw.items():
        if index is None:
            continue  # "ignore"
        field = by_value.get(key)
        if field is None:
            problems[str(key)[:40]] = "unknown_field"
        elif isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < n_columns:
            problems[key] = "invalid_column"
        else:
            mapping[field] = index
    used: set[int] = set()
    for field, index in mapping.items():
        if index in used:
            problems.setdefault(field.value, "column_used_twice")
        used.add(index)
    for field in REQUIRED:
        if field not in mapping and field.value not in problems:
            problems[field.value] = "not_mapped"
    if problems:
        order = list(by_value)
        raise InvalidMapping(dict(sorted(problems.items(), key=lambda p: order.index(p[0]) if p[0] in order else len(order))))
    return mapping


def apply_mapping(row: list[str], mapping: dict[ImportField, int]) -> dict[ImportField, str]:
    """Every field, `""` for the ones with no column: an unmapped column is dropped here and goes no further."""
    return {f: (row[mapping[f]] if f in mapping else "") for f in ImportField}


def headings_key(headings: list[str]) -> str:
    """The exact set of headings (order and repeats don't matter), hashed."""
    return hashlib.sha256("\x00".join(sorted(set(headings))).encode()).hexdigest()


def mapping_to_headings(mapping: dict[ImportField, int], headings: list[str]) -> dict[str, str]:
    return {f.value: headings[i] for f, i in mapping.items()}


def headings_to_mapping(saved: dict[str, str], headings: list[str]) -> dict[ImportField, int]:
    """A remembered `{field: heading}` as `{field: index}` in this sheet; fields no longer known are dropped."""
    by_value = {f.value: f for f in ImportField}
    return {by_value[k]: headings.index(h) for k, h in saved.items() if k in by_value and h in headings}
