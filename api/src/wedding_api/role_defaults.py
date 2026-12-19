"""Which Roles hold a Permission by default, where the Super Admin can change it (ticket #86).

For most Permissions this is the registry's `default_roles`. For the ones in `SETTING_DRIVEN` the
registry's value is only the starting point: the stored setting decides (Enter RSVPs: none at
first). The one access check, the grants service and My access all ask here, never the registry,
so a change to the setting applies on the very next request.
"""

from __future__ import annotations

import sqlalchemy as sa

from .permissions import REGISTRY

SETTING_DRIVEN = frozenset({"enter_rsvps"})


def default_roles_map(conn: sa.Connection) -> dict[str, frozenset[str]]:
    stored = conn.execute(sa.text("SELECT default_roles FROM enter_rsvps_rules WHERE id = 1")).scalar()
    out = {name: p.default_roles for name, p in REGISTRY.items()}
    if "enter_rsvps" in REGISTRY:
        out["enter_rsvps"] = frozenset(stored or [])
    return out


def default_roles(conn: sa.Connection, name: str) -> frozenset[str]:
    return default_roles_map(conn).get(name, frozenset())
