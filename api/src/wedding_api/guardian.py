"""Guardian consent before a minor's details (Spec 4.1, #211; ADR-023).

    require_for(conn, guest)     raises ConsentRequired("guardian") for a minor without a current one

**Every endpoint that writes a minor's optional details from a link (age, Diet, Food Needs, Access
Needs, a Health Note, an ID Proof) calls `require_for` in its write's transaction** (Spec 4.3's
details route, Spec 9.1's upload). `guest` is a dict with `id` and `age_group`, as
`Households.for_link` gives it.

Importing this module registers the `guardian` withdrawal handler: the child's Health Note and ID
Proof go through their own kinds' handlers, then age, Diet and needs are erased
(`Households.erase_minor_details`). Name and attendance stay.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa

from . import consents
from .consent_wordings import GUARDIAN, HEALTH_NOTE, ID_PROOF
from .households import Households


def require_for(conn: sa.Connection, guest: dict) -> None:
    if guest["age_group"] != "adult":
        consents.require(conn, GUARDIAN, consents.Subject.guest(guest["id"]))


def _withdrawn(conn: sa.Connection, consent: dict, now: datetime) -> None:
    guest_id, via, link_id = consent["subject_guest_id"], consent["withdrawn_via"], uuid.UUID(str(consent["link_id"]))
    # A Guest who is no longer a minor (staff corrected the age) keeps their own details.
    if not Households.is_minor(conn, uuid.UUID(guest_id), now):
        return
    consents.withdraw_covered(
        conn, guest_id, (HEALTH_NOTE, ID_PROOF, GUARDIAN), via=via, link_id=link_id, now=now,
        by_guest_id=consent["withdrawn_by_guest_id"],
    )
    Households.erase_minor_details(conn, uuid.UUID(guest_id), link_id, now)


consents.register_withdrawal_handler(GUARDIAN, _withdrawn)
