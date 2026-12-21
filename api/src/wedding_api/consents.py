"""The Consent store (Spec 2.4, #147; ADR-024): one row per Consent given, kept after withdrawal.

    consent_id = consents.record(conn, kind, subject_guest_id=, given=ConsentGiven, now=)
    consents.withdraw(conn, consent_ids, by=, how=, now=)

Minimal on purpose: only the kind `health_note` exists, recorded by the Health Notes module in
the same transaction as its note. Spec 4.1 adds the Privacy Notice, ID Proof and guardian kinds,
Household subjects and the link flows without reshaping it. Callers pass their own connection so
the Consent and what rests on it are written together or not at all. Whether a Consent is
acceptable (current wording, who may give it) is the caller's rule; the database refuses unknown
kinds and ways, and a staff-relayed Consent without its relayer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa

KINDS = ("health_note",)
GIVEN_AS = ("self", "guardian")
GIVEN_VIA = ("staff_on_behalf", "link")
WITHDRAWN_HOW = ("withdrawn", "replaced", "guest_removed", "purged")


@dataclass(frozen=True)
class ConsentGiven:
    """Who agreed and how: a Guest as `self` or as `guardian` of a minor, relayed by a staff User
    (`staff_on_behalf`) or given on a link (`link`, `relayed_by=None`), to a wording version."""

    given_by_guest_id: uuid.UUID
    given_as: str
    relayed_by: uuid.UUID | None
    given_via: str
    wording_key: str
    wording_version: int


def record(conn: sa.Connection, kind: str, *, subject_guest_id: uuid.UUID, given: ConsentGiven, now: datetime) -> uuid.UUID:
    if kind not in KINDS:
        raise ValueError(f"unknown consent kind {kind!r}")
    consent_id = uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO consents (id, kind, subject_guest_id, given_by_guest_id, given_as, relayed_by, given_via,"
            " wording_key, wording_version, given_at)"
            " VALUES (:id, :kind, :subject, :by, :as_, :relayed, :via, :key, :version, :now)"
        ),
        {
            "id": consent_id, "kind": kind, "subject": subject_guest_id, "by": given.given_by_guest_id,
            "as_": given.given_as, "relayed": given.relayed_by, "via": given.given_via,
            "key": given.wording_key, "version": given.wording_version, "now": now,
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
            "SELECT id, kind, subject_guest_id, given_by_guest_id, given_as, relayed_by, given_via, wording_key,"
            " wording_version, given_at, withdrawn_at, withdrawn_by, withdrawn_how FROM consents WHERE id = :id"
        ),
        {"id": consent_id},
    ).one_or_none()
    if row is None:
        return None
    out = dict(row._mapping)
    for key in ("id", "subject_guest_id", "given_by_guest_id", "relayed_by", "withdrawn_by"):
        out[key] = str(out[key]) if out[key] is not None else None
    for key in ("given_at", "withdrawn_at"):
        out[key] = out[key].isoformat() if out[key] is not None else None
    return out
