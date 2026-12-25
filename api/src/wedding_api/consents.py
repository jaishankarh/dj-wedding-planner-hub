"""The Consent module (Spec 2.4, #147; Spec 4.1, #207; ADR-024): the only code that writes Consents.
One row per Consent given, kept after withdrawal.

    wording(conn, kind, language, values=, version=None) -> Shown   the words, their version, the language served
    give(conn, kind, subject, version=, language=, via=, now=)      a Consent on the current version
    has_current(conn, kind, subject) / has_earlier(...)             a live one on the current / an older version
    require(conn, kind, subject)                                    raises ConsentRequired
    record(conn, kind, ...)                                         the low-level write (Health Notes, seed)
    withdraw(conn, consent_ids, by=, how=, now=)

A Consent's subject is a Guest or a Household (`Subject`). The kinds are `health_note` (Spec 2.4,
given by a Guest as themself or a guardian) and `privacy_notice` (Spec 4.1: given on a link, to the
versions in `consent_wordings.py`). Callers pass their own connection so the Consent and what rests
on it are written together or not at all. Whether a Health Note Consent is acceptable (current
wording, who may give it) is that caller's rule; the database refuses unknown kinds and ways, a
staff-relayed Consent without its relayer and a Privacy Notice Consent without its language.
Nothing here logs: callers log ids, kinds, versions and languages only.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa

from . import consent_wordings, translations
from .consent_wordings import PRIVACY_NOTICE, current_version
from .magic_links import GUEST, LinkScope

KINDS = ("health_note", PRIVACY_NOTICE)
GIVEN_AS = ("self", "guardian")
GIVEN_VIA = ("staff_on_behalf", "link", "household_link", "guest_link", "card_qr")
WITHDRAWN_HOW = ("withdrawn", "replaced", "guest_removed", "purged")


class StaleWording(Exception):
    """The version agreed to isn't the current one."""


class ConsentRequired(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


@dataclass(frozen=True)
class Subject:
    """Whom a Consent covers: a Guest or a Household, exactly one."""

    guest_id: uuid.UUID | None = None
    household_id: uuid.UUID | None = None

    def __post_init__(self):
        if (self.guest_id is None) == (self.household_id is None):
            raise ValueError("a Consent's subject is a Guest or a Household, exactly one")

    @classmethod
    def guest(cls, guest_id: uuid.UUID) -> "Subject":
        return cls(guest_id=guest_id)

    @classmethod
    def household(cls, household_id: uuid.UUID) -> "Subject":
        return cls(household_id=household_id)

    @classmethod
    def of_link(cls, scope: LinkScope) -> "Subject":
        """Each link accepts for itself: a Guest Link's Guest; a Household Link's (and later the Card QR's) Household."""
        return cls.guest(scope.guest_id) if scope.kind == GUEST else cls.household(scope.household_id)


@dataclass(frozen=True)
class ConsentGiven:
    """Who agreed and how, to which wording. A Health Note: a Guest as `self` or as `guardian`,
    relayed by a staff User (`staff_on_behalf`) or on a link. A Privacy Notice on a Household Link
    names no person (`given_by_guest_id` and `given_as` are None)."""

    given_by_guest_id: uuid.UUID | None
    given_as: str | None
    relayed_by: uuid.UUID | None
    given_via: str
    wording_key: str
    wording_version: int
    language: str | None = None  # the language it was shown in


@dataclass(frozen=True)
class Shown:
    version: int
    language: str  # the language served: "en" when nothing of the wording is translated
    summary: tuple[str, ...]
    more: tuple[tuple[str, tuple[str, ...]], ...]  # (heading, paragraphs)
    change: str | None


def wording(
    conn: sa.Connection, kind: str, language: str, values: dict | None = None, version: int | None = None,
) -> Shown:
    """A version of a kind's wording (default: the current one) in `language`, its parameters filled.
    Each string falls back to English on its own, as everywhere (translations.py)."""
    version = current_version(kind) if version is None else version
    parts = consent_wordings.WORDINGS[kind][version]
    translated = False

    def show(key: str) -> str:
        nonlocal translated
        template = translations.text(conn, key, language)
        translated = translated or template != translations.catalogue()[key].english
        return translations.fill(template, values or {})

    summary = tuple(show(key) for key in parts.summary)
    more = tuple((show(s.title), tuple(show(key) for key in s.text)) for s in parts.more)
    change = show(parts.change) if parts.change else None
    return Shown(version, language if translated else "en", summary, more, change)


def _live(subject: Subject) -> tuple[str, dict]:
    column = "subject_guest_id" if subject.guest_id is not None else "subject_household_id"
    return f"{column} = :subject AND kind = :kind AND withdrawn_at IS NULL", {"subject": subject.guest_id or subject.household_id}


def has_current(conn: sa.Connection, kind: str, subject: Subject) -> bool:
    """A Consent on the current version that hasn't been withdrawn."""
    where, params = _live(subject)
    return conn.execute(
        sa.text(f"SELECT 1 FROM consents WHERE {where} AND wording_version = :version LIMIT 1"),
        {**params, "kind": kind, "version": current_version(kind)},
    ).first() is not None


def has_earlier(conn: sa.Connection, kind: str, subject: Subject) -> bool:
    """A live Consent on an older version: what makes the next visit say the wording was updated."""
    where, params = _live(subject)
    return conn.execute(
        sa.text(f"SELECT 1 FROM consents WHERE {where} AND wording_version < :version LIMIT 1"),
        {**params, "kind": kind, "version": current_version(kind)},
    ).first() is not None


def require(conn: sa.Connection, kind: str, subject: Subject) -> None:
    if not has_current(conn, kind, subject):
        raise ConsentRequired(kind)


def give(
    conn: sa.Connection, kind: str, subject: Subject, *, version: int, language: str, via: str, now: datetime,
) -> uuid.UUID | None:
    """Record that the subject agreed, on a link, to `version` of `kind` shown in `language`:
    the new Consent's id, or None if they already had. `StaleWording` unless it is the current
    version. A Guest agrees as themself. The caller holds a lock that serialises the subject."""
    if version != current_version(kind):
        raise StaleWording
    if has_current(conn, kind, subject):
        return None
    person = subject.guest_id
    given = ConsentGiven(person, "self" if person else None, None, via, kind, version, language)
    return record(conn, kind, subject_guest_id=subject.guest_id, subject_household_id=subject.household_id, given=given, now=now)


def record(
    conn: sa.Connection, kind: str, *, subject_guest_id: uuid.UUID | None = None,
    subject_household_id: uuid.UUID | None = None, given: ConsentGiven, now: datetime, consent_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """The one INSERT. With a fixed `consent_id` (the seed) an existing row is left as it is."""
    if kind not in KINDS:
        raise ValueError(f"unknown consent kind {kind!r}")
    fixed, consent_id = consent_id is not None, consent_id or uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO consents (id, kind, subject_guest_id, subject_household_id, given_by_guest_id, given_as,"
            " relayed_by, given_via, wording_key, wording_version, language, given_at)"
            " VALUES (:id, :kind, :guest, :household, :by, :as_, :relayed, :via, :key, :version, :language, :now)"
            + (" ON CONFLICT DO NOTHING" if fixed else "")
        ),
        {
            "id": consent_id, "kind": kind, "guest": subject_guest_id, "household": subject_household_id,
            "by": given.given_by_guest_id, "as_": given.given_as, "relayed": given.relayed_by, "via": given.given_via,
            "key": given.wording_key, "version": given.wording_version, "language": given.language, "now": now,
        },
    )
    return consent_id


def withdraw(conn: sa.Connection, consent_ids: list[uuid.UUID], *, by: uuid.UUID | None, how: str, now: datetime) -> None:
    """Mark these Consents withdrawn (who, when, how). Already withdrawn ones keep their first mark."""
    if how not in WITHDRAWN_HOW:
        raise ValueError(f"unknown withdrawal {how!r}")
    if not consent_ids:
        return
    conn.execute(
        sa.text(
            "UPDATE consents SET withdrawn_at = :now, withdrawn_by = :by, withdrawn_how = :how"
            " WHERE id = ANY(:ids) AND withdrawn_at IS NULL"
        ),
        {"ids": list(consent_ids), "now": now, "by": by, "how": how},
    )


def read(conn: sa.Connection, consent_id: uuid.UUID) -> dict | None:
    row = conn.execute(
        sa.text(
            "SELECT id, kind, subject_guest_id, subject_household_id, given_by_guest_id, given_as, relayed_by,"
            " given_via, wording_key, wording_version, language, given_at, withdrawn_at, withdrawn_by, withdrawn_how"
            " FROM consents WHERE id = :id"
        ),
        {"id": consent_id},
    ).one_or_none()
    if row is None:
        return None
    out = dict(row._mapping)
    for key in ("id", "subject_guest_id", "subject_household_id", "given_by_guest_id", "relayed_by", "withdrawn_by"):
        out[key] = str(out[key]) if out[key] is not None else None
    for key in ("given_at", "withdrawn_at"):
        out[key] = out[key].isoformat() if out[key] is not None else None
    return out
