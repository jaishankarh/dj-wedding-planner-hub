"""Seed step: invented Health Notes (Spec 2.4, #150), dev only.

Three invented notes on the first Guest of the second, third and fourth seed Households (never the
Known Seed Guest's Household), each with its Consent: given by the Guest themself, relayed by
`admin-1`, `staff_on_behalf`, the current wording. Sealed with the fake sealer through the Health Notes
module (`seed_note`), the only code that writes the table. A second run adds nothing.

Dev only: staging's ops function can't use the Health Notes KMS key (Spec 0.2 #158, by design), so a
staging tester enters notes through the screens instead (which tries the consent flow for real).
The seed holder of View Health Notes is `coordinator-2` (`seed_grants.py`).
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa

from . import health_notes
from .health_notes import ConsentGiven
from .seed_data import build_cast, guest_ages, staff_id

NOTES = [
    (["diabetic"], "Needs a snack by 11 if lunch runs late"),
    (["high_bp"], "Takes tablets after breakfast"),
    (["diabetic", "other"], "Uses a walking stick; avoid long waits standing"),
]
AT = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)  # fixed and in the past


def health_notes_step(conn: sa.Connection, ctx) -> None:
    if ctx.sealed_data is None:
        return
    relayer = staff_id("admin-1")
    if conn.execute(sa.text("SELECT 1 FROM users WHERE id = :id"), {"id": relayer}).first() is None:
        return
    cast = build_cast(ctx.size, ctx.mailbox)
    ages = guest_ages(cast)
    for household, (conditions, note) in zip(cast.households[1:4], NOTES):
        guest = household.guests[0]
        age = ages.get(guest.id)
        if age is not None and (age.birth_date is not None or (age.stated_age is not None and age.stated_age < 18)):
            continue  # seed notes rest on the Guest's own consent, so adults only
        consent = ConsentGiven(
            given_by_guest_id=guest.id, given_as="self", relayed_by=relayer, given_via="staff_on_behalf",
            wording_key=health_notes.WORDING_KEY, wording_version=health_notes.WORDING_VERSION,
        )
        health_notes.seed_note(conn, ctx.sealed_data, guest.id, conditions, note, consent, relayer, AT)
