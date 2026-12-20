"""The column mapper (Spec 2.3): which sheet column means which import field.

The field list is a closed enumeration, so nothing can be mapped to anything else: there is no
Health Note field and a column that isn't mapped is dropped and never stored (ADR-006, ADR-023). A
test asserts the list holds nothing health-related.

Today a sheet must carry the template's headings (`TEMPLATE_HEADINGS`; the first five are required, any order); the
mapping is then the identity. Later tickets add synonyms, suggestions and a mapping the uploader
corrects: they change `map_headings` and nothing downstream, which only sees `field -> column index`.
"""

from __future__ import annotations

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


TEMPLATE_HEADINGS = (
    "Household name", "Guest name", "Side", "phone", "email",
    "phone 2", "phone 3", "email 2", "address", "city", "postal code", "country",
    "preferred channel", "preferred language", "diet", "food needs", "access needs", "birth date", "age",
)
REQUIRED_HEADINGS = TEMPLATE_HEADINGS[:5]  # the first five must be there; the rest may be left out
_BY_HEADING = dict(zip(TEMPLATE_HEADINGS, ImportField, strict=True))


class MappingRefused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def template_csv() -> str:
    return ",".join(TEMPLATE_HEADINGS) + "\r\n"


def map_headings(headings: list[str]) -> dict[ImportField, int]:
    """field -> column index, or `MappingRefused("wrong_headings")` when the headings aren't the template's."""
    if len(set(headings)) != len(headings) or not set(REQUIRED_HEADINGS) <= set(headings) or not set(headings) <= set(TEMPLATE_HEADINGS):
        raise MappingRefused("wrong_headings")
    return {_BY_HEADING[h]: i for i, h in enumerate(headings)}


def apply_mapping(row: list[str], mapping: dict[ImportField, int]) -> dict[ImportField, str]:
    return {f: (row[mapping[f]] if f in mapping else "") for f in ImportField}
