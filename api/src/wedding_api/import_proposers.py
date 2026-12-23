"""Who a sheet's proposers are (Spec 2.3, #146): the staff emails of the proposer column, looked up once.

    resolve(conn, access, accept, emails, lock=False) -> {email: {"id", "name", "active", "may_propose", "may_accept",
                                                                 "quota", "used"}}

An email that is nobody's is left out. `may_propose` is the Propose Households Permission (never a Role);
`may_accept` is Spec 2.2's one "may accept for" rule, asked of the uploader's `AcceptReach`; `quota` and `used` are
Spec 2.2's counter (`planning.usage`, `planning_settings.effective_quota`). The answer is part of the preview's
fingerprint, so a Quota, a proposal, a Reporting Admin or a deactivation that changes after the preview makes it
stale. `lock=True` (Apply) locks those Users first, as `planning.check_quota` does, so the counts can't move before
the import is written. Reads only; never writes, never logs.
"""

from __future__ import annotations

import sqlalchemy as sa

from .access import AcceptReach, Access
from .planning import usage
from .planning_settings import effective_quota


def resolve(conn: sa.Connection, access: Access, accept: AcceptReach, emails: set[str], lock: bool = False) -> dict[str, dict]:
    if not emails:
        return {}
    clause, params = accept.proposers_clause("u")
    people = conn.execute(
        sa.text(
            f"SELECT u.id, lower(u.email) AS email, u.name, u.active, {clause} AS may_accept FROM users u"
            " WHERE lower(u.email) = ANY(:emails) ORDER BY u.id" + (" FOR UPDATE" if lock else "")
        ),
        {"emails": sorted(emails), **params},
    ).all()
    counts = usage(conn, [p.id for p in people])
    out = {}
    for person in people:
        proposed, accepted = counts.get(person.id, (0, 0))
        found = effective_quota(conn, person.id)
        out[person.email] = {
            "id": str(person.id), "name": person.name, "active": person.active, "may_accept": person.may_accept,
            "may_propose": person.active and access.may(person, "propose_households"),
            "quota": found["quota"] if found else 0, "used": proposed + accepted,
        }
    return out
