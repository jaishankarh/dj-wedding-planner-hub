"""The column mapper (Spec 2.3): which sheet column means which import field.

The field list is a closed enumeration, so nothing can be mapped to anything else: there is no
Health Note field and a column that isn't mapped is dropped and never stored (ADR-006, ADR-023). A
test asserts the list holds nothing health-related.

Today a sheet must carry the template's headings exactly (`TEMPLATE_HEADINGS`, in this order); the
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


TEMPLATE_HEADINGS = ("Household name", "Guest name", "Side", "phone", "email")
_BY_HEADING = dict(zip(TEMPLATE_HEADINGS, ImportField, strict=True))


class MappingRefused(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def template_csv() -> str:
    return ",".join(TEMPLATE_HEADINGS) + "\r\n"


def map_headings(headings: list[str]) -> dict[ImportField, int]:
    """field -> column index, or `MappingRefused("wrong_headings")` when the headings aren't the template's."""
    if sorted(headings) != sorted(TEMPLATE_HEADINGS) or len(set(headings)) != len(headings):
        raise MappingRefused("wrong_headings")
    return {_BY_HEADING[h]: i for i, h in enumerate(headings)}


def apply_mapping(row: list[str], mapping: dict[ImportField, int]) -> dict[ImportField, str]:
    return {f: row[i] for f, i in mapping.items()}
