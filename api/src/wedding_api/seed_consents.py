"""Seed step: who has accepted the Privacy Notice (Spec 4.1, #207). Dev and staging, like every seed.

Every seed Household (on its Household Link) and its first Guest (on a Guest Link) have accepted the
current version, in the Household's Preferred Language, except:

- `NOT_YET` (household-008): neither has, so its links open on the notice;
- `OLDER` (household-009): both accepted version 1 only, so its links say the notice was updated.

Ids and times are fixed, so a second run adds nothing, and an acceptance made in the app stays.
Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from . import consents
from .consent_wordings import PRIVACY_NOTICE, current_version
from .seed_data import SEED_NAMESPACE, build_cast

ACCEPTED_AT = datetime(2026, 12, 20, 5, 0, tzinfo=UTC)
NOT_YET = 7  # index in the cast
OLDER = 8


def consents_step(conn: sa.Connection, ctx) -> None:
    languages = dict(conn.execute(sa.text("SELECT id, preferred_language FROM households")).all())
    for index, household in enumerate(build_cast(ctx.size, ctx.mailbox).households):
        if index == NOT_YET:
            continue
        version = 1 if index == OLDER else current_version(PRIVACY_NOTICE)
        language = languages[household.id]
        first = household.guests[0]
        for kind_of_link, guest_id in (("household_link", None), ("guest_link", first.id)):
            consents.record(
                conn, PRIVACY_NOTICE,
                subject_guest_id=guest_id, subject_household_id=None if guest_id else household.id,
                given=consents.ConsentGiven(
                    guest_id, "self" if guest_id else None, None, kind_of_link, PRIVACY_NOTICE, version, language
                ),
                now=ACCEPTED_AT,
                consent_id=uuid.uuid5(SEED_NAMESPACE, f"consent:privacy:{household.key}:{kind_of_link}"),
            )
