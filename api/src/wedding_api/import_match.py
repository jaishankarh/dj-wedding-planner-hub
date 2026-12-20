"""The matcher (Spec 2.3): which existing Household, if any, a group of sheet rows is.

Today nothing is matched: every Household in a sheet is a Create (the thin slice, #142). The ticket
that adds re-upload (Update and Skip, by same name plus a shared Contact) fills `match_existing`
in; the planner already takes its answer as a mapping from the Household's name key to the existing
Household, so nothing downstream changes.
"""

from __future__ import annotations

import sqlalchemy as sa


def match_existing(conn: sa.Connection, name_keys: list[str]) -> dict[str, dict]:
    """name key -> the existing Household it is (none yet)."""
    return {}
