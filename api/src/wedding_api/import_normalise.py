"""The normalizer (Spec 2.3): one mapped row of strings in, clean values and field-level errors out.

Pure: no database, no clock, never raises on bad input. Phones and emails go through the one shared
`contact_normalise` (so the same number is the same Contact however it was typed); a value that can't
be accepted becomes an error `{field, code}` that never carries the value. Blank means "not given".
Later tickets add Diet, Language, birth dates and the rest here.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .contact_normalise import InvalidContact, normalise_email, normalise_phone
from .import_mapper import ImportField

NAME_MAX = 200
_SIDES = {
    "bride": "bride", "bride's side": "bride", "brides side": "bride", "bride side": "bride", "bride's": "bride",
    "groom": "groom", "groom's side": "groom", "grooms side": "groom", "groom side": "groom", "groom's": "groom",
}


@dataclass
class NormalRow:
    household_name: str = ""
    guest_name: str = ""
    side: str | None = None
    phone: str | None = None
    email: str | None = None
    errors: list[tuple[str, str]] = field(default_factory=list)  # (field, code)


def clean_name(value: str) -> str:
    return " ".join(value.split())


def name_key(value: str) -> str:
    """Names match ignoring capitals and extra spaces."""
    return clean_name(value).casefold()


def normalise_row(raw: dict[ImportField, str]) -> NormalRow:
    row = NormalRow(household_name=clean_name(raw[ImportField.HOUSEHOLD_NAME]), guest_name=clean_name(raw[ImportField.GUEST_NAME]))
    for key, value in (("household_name", row.household_name), ("guest_name", row.guest_name)):
        if not value:
            row.errors.append((key, "required"))
        elif len(value) > NAME_MAX:
            row.errors.append((key, "too_long"))
    side = raw[ImportField.SIDE].strip().casefold()
    if side:
        row.side = _SIDES.get(" ".join(side.split()))
        if row.side is None:
            row.errors.append(("side", "invalid_side"))
    for key, reader in (("phone", normalise_phone), ("email", normalise_email)):
        cell = raw[ImportField(key)].strip()
        if cell:
            try:
                setattr(row, key, reader(cell))
            except InvalidContact:
                row.errors.append((key, f"invalid_{key}"))
    return row
