"""Which Roles hold a Permission by default, where the Super Admin can change it (ticket #86).

For most Permissions this is the registry's `default_roles`. For Enter RSVPs and Edit Translations
the registry's value is ignored: the stored setting decides (none at first for Enter RSVPs; Admin,
Inviter and Coordinator for Edit Translations, Spec 4.2). The one access check, the grants service and My access all ask here, never the registry,
so a change to the setting applies on the very next request.
"""

from __future__ import annotations

import sqlalchemy as sa

from .permissions import REGISTRY


def default_roles_map(conn: sa.Connection) -> dict[str, frozenset[str]]:
    stored = conn.execute(sa.text("SELECT default_roles FROM enter_rsvps_rules WHERE id = 1")).scalar()
    out = {name: p.default_roles for name, p in REGISTRY.items()}
    if "enter_rsvps" in REGISTRY:
        out["enter_rsvps"] = frozenset(stored or [])
    if "edit_translations" in REGISTRY:
        translators = conn.execute(sa.text("SELECT default_roles FROM edit_translations_rules WHERE id = 1")).scalar()
        out["edit_translations"] = frozenset(translators or [])
    return out


def default_roles(conn: sa.Connection, name: str) -> frozenset[str]:
    return default_roles_map(conn).get(name, frozenset())
