"""The Consent module (Spec 2.4, #147; Spec 4.1, #207; ADR-024): the only code that writes Consents.
One row per Consent given, kept after withdrawal.

    wording(conn, kind, language, values=, version=None) -> Shown   the words, their version, the language served
    give(conn, kind, subject, version=, language=, via=, now=)      a Consent on the current version
    has_current(conn, kind, subject) / has_earlier(...)             a live one on the current / an older version
    require(conn, kind, subject)                                    raises ConsentRequired
    record(conn, kind, ...)                                         the low-level write (Health Notes, seed)
    withdraw(conn, consent_ids, by=, how=, now=, via=)              mark them withdrawn
    listed(conn, household_id, guest_id)                            what a link's Your consents shows
    withdraw_listed(conn, consent, via=, now=)                      run the kind's handler, then mark it
    register_withdrawal_handler(kind, handler) / withdrawable(kind)

Withdrawing an optional Consent from a link runs the **withdrawal handler** its kind registered
(`handler(conn, consent, now)`, which deletes the data the Consent covers) and marks the Consent in
the same transaction. A kind with no handler can't be withdrawn; the Privacy Notice never can.

A Consent's subject is a Guest or a Household (`Subject`). The kinds are `health_note` (Spec 2.4,
given by a Guest as themself or a guardian), `privacy_notice` (Spec 4.1: given on a link) and
`id_proof` (Spec 4.1, #210: the wording and step; Spec 9.1 builds the upload and its withdrawal
handler) and `guardian` (#211: an adult of the Household agrees for a minor; `guardian.py`). Their versions are in `consent_wordings.py`. Callers pass their own connection so the Consent and what rests
on it are written together or not at all. Whether a Health Note Consent is acceptable (current
wording, who may give it) is that caller's rule; the database refuses unknown kinds and ways, a
staff-relayed Consent without its relayer and a Privacy Notice Consent without its language.
Nothing here logs: callers log ids, kinds, versions and languages only.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa

from . import consent_wordings, translations
from .consent_wordings import GUARDIAN, HEALTH_NOTE, ID_PROOF, PRIVACY_NOTICE, current_version
from .magic_links import GUEST, LinkScope

KINDS = (HEALTH_NOTE, PRIVACY_NOTICE, ID_PROOF, GUARDIAN)
GIVEN_AS = ("self", "guardian")
GIVEN_VIA = ("staff_on_behalf", "link", "household_link", "guest_link", "card_qr")
WITHDRAWN_HOW = ("withdrawn", "replaced", "guest_removed", "purged")
WITHDRAWN_VIA = ("household_link", "guest_link", "card_qr", "staff")

Handler = Callable[[sa.Connection, dict, datetime], None]
_HANDLERS: dict[str, Handler] = {}


def register_withdrawal_handler(kind: str, handler: Handler) -> None:
    """How a Consent of this kind is taken back: `handler(conn, consent, now)` deletes what it covers,
    in the caller's transaction (`consent` as `read` gives it). One handler per kind (the last wins)."""
    if kind not in KINDS or kind == PRIVACY_NOTICE:
        raise ValueError(f"the consent kind {kind!r} can't be withdrawn")
    _HANDLERS[kind] = handler


def withdrawable(kind: str) -> bool:
    return kind in _HANDLERS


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


def current_giver(conn: sa.Connection, kind: str, subject: Subject) -> uuid.UUID:
    """Who gave the live current-version Consent (`require` first)."""
    where, params = _live(subject)
    return conn.execute(
        sa.text(f"SELECT given_by_guest_id FROM consents WHERE {where} AND wording_version = :version LIMIT 1"),
        {**params, "kind": kind, "version": current_version(kind)},
    ).scalar_one()


def require(conn: sa.Connection, kind: str, subject: Subject) -> None:
    if not has_current(conn, kind, subject):
        raise ConsentRequired(kind)


def give(
    conn: sa.Connection, kind: str, subject: Subject, *, version: int, language: str, via: str, now: datetime,
    guardian: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """Record that the subject agreed, on a link, to `version` of `kind` shown in `language`:
    the new Consent's id, or None if they already had. `StaleWording` unless it is the current
    version. A Guest agrees as themself, or `guardian` (an adult the caller has checked) agrees for them.
    The caller holds a lock that serialises the subject."""
    if version != current_version(kind):
        raise StaleWording
    if has_current(conn, kind, subject):
        return None
    person = guardian or subject.guest_id
    as_ = "guardian" if guardian else "self" if person else None
    given = ConsentGiven(person, as_, None, via, kind, version, language)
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


def withdraw(
    conn: sa.Connection, consent_ids: list[uuid.UUID], *, by: uuid.UUID | None, how: str, now: datetime,
    via: str | None = None, by_guest_id: uuid.UUID | None = None,
) -> None:
    """Mark these Consents withdrawn (who, when, how, on which link or by staff). `by` is a staff
    User; `by_guest_id` the adult of a Guest Link (a Household Link names no one). Already withdrawn
    ones keep their first mark."""
    if how not in WITHDRAWN_HOW or (via is not None and via not in WITHDRAWN_VIA):
        raise ValueError(f"unknown withdrawal {how!r} via {via!r}")
    if not consent_ids:
        return
    conn.execute(
        sa.text(
            "UPDATE consents SET withdrawn_at = :now, withdrawn_by = :by, withdrawn_how = :how, withdrawn_via = :via,"
            " withdrawn_by_guest_id = :by_guest WHERE id = ANY(:ids) AND withdrawn_at IS NULL"
        ),
        {"ids": list(consent_ids), "now": now, "by": by, "how": how, "via": via, "by_guest": by_guest_id},
    )


def read(conn: sa.Connection, consent_id: uuid.UUID) -> dict | None:
    row = conn.execute(
        sa.text(
            "SELECT id, kind, subject_guest_id, subject_household_id, given_by_guest_id, given_as, relayed_by,"
            " given_via, wording_key, wording_version, language, given_at, withdrawn_at, withdrawn_by, withdrawn_how,"
            " withdrawn_via, withdrawn_by_guest_id"
            " FROM consents WHERE id = :id"
        ),
        {"id": consent_id},
    ).one_or_none()
    if row is None:
        return None
    out = dict(row._mapping)
    for key in ("id", "subject_guest_id", "subject_household_id", "given_by_guest_id", "relayed_by", "withdrawn_by", "withdrawn_by_guest_id"):
        out[key] = str(out[key]) if out[key] is not None else None
    for key in ("given_at", "withdrawn_at"):
        out[key] = out[key].isoformat() if out[key] is not None else None
    return out


def listed(conn: sa.Connection, household_id: uuid.UUID, guest_ids: list[uuid.UUID] | None) -> list[dict]:
    """What a link may see of its Consents, newest first: a Household Link (`guest_ids` None) the
    Household's and its live Guests'; a Guest Link only those of the Guests it acts for. Live ones and
    those taken back (`withdrawn`); replaced, purged and removed ones are left out. `current`: given on
    the current wording. Never a staff User's name."""
    rows = conn.execute(
        sa.text(
            "SELECT c.id, c.kind, c.subject_guest_id, s.name AS subject_name, c.given_by_guest_id,"
            " g.name AS giver_name, c.given_as, c.given_via, c.wording_version, c.language, c.given_at, c.withdrawn_at"
            " FROM consents c"
            " LEFT JOIN guests s ON s.id = c.subject_guest_id"
            " LEFT JOIN guests g ON g.id = c.given_by_guest_id"
            " WHERE (c.subject_household_id = :household OR (s.household_id = :household AND s.removed_at IS NULL))"
            " AND (CAST(:guests AS uuid[]) IS NULL OR c.subject_guest_id = ANY(CAST(:guests AS uuid[])))"
            " AND (c.withdrawn_at IS NULL OR c.withdrawn_how = 'withdrawn')"
            " ORDER BY c.given_at DESC, c.kind, c.id"
        ),
        {"household": household_id, "guests": guest_ids},
    ).all()

    def person(pid, name):
        return None if pid is None else {"id": str(pid), "name": name}

    return [
        {
            "id": str(r.id),
            "kind": r.kind,
            "guest": person(r.subject_guest_id, r.subject_name),
            "given_by": person(r.given_by_guest_id, r.giver_name),
            "given_as": r.given_as,
            "via": r.given_via,
            "version": r.wording_version,
            "current": r.wording_version == current_version(r.kind),
            "language": r.language,
            "given_at": r.given_at.isoformat(),
            "withdrawn_at": r.withdrawn_at.isoformat() if r.withdrawn_at else None,
            "withdrawable": r.withdrawn_at is None and withdrawable(r.kind),
        }
        for r in rows
    ]


class NotWithdrawable(Exception):
    pass


def withdraw_covered(
    conn: sa.Connection, subject_guest_id: str, kinds: tuple[str, ...], *, via: str, link_id: uuid.UUID, now: datetime,
    by_guest_id: uuid.UUID | None = None,
) -> None:
    """Take back every live Consent of these kinds about one Guest, running each kind's handler if it
    has one (guardian consent covers the child's Health Note and ID Proof)."""
    ids = conn.execute(
        sa.text(
            "SELECT id FROM consents WHERE subject_guest_id = :g AND kind = ANY(:k) AND withdrawn_at IS NULL"
        ),
        {"g": subject_guest_id, "k": list(kinds)},
    ).scalars().all()
    for consent_id in ids:
        consent = {**read(conn, consent_id), "withdrawn_via": via, "link_id": link_id}
        handler = _HANDLERS.get(consent["kind"])
        if handler is not None and consent["kind"] != GUARDIAN:
            handler(conn, consent, now)
        withdraw(conn, [consent_id], by=None, how="withdrawn", via=via, now=now, by_guest_id=by_guest_id)


def withdraw_listed(
    conn: sa.Connection, consent_id: uuid.UUID, *, via: str, now: datetime, link_id: uuid.UUID,
    by_guest_id: uuid.UUID | None = None,
) -> str:
    """Take back a Consent the caller has found in `listed` (so it is in the link's scope): run its
    kind's handler (the Consent it gets names who is withdrawing: `withdrawn_via`, `link_id`,
    `withdrawn_by_guest_id`) and mark it
    `withdrawn`, in this transaction. Already withdrawn: nothing happens.
    `NotWithdrawable` for a kind without a handler. Returns the kind."""
    consent = read(conn, consent_id)
    handler = _HANDLERS.get(consent["kind"])
    if handler is None:
        raise NotWithdrawable
    if consent["withdrawn_at"] is None:
        handler(conn, {**consent, "withdrawn_via": via, "link_id": link_id, "withdrawn_by_guest_id": by_guest_id}, now)
        withdraw(conn, [consent_id], by=None, how="withdrawn", via=via, now=now, by_guest_id=by_guest_id)
    return consent["kind"]
