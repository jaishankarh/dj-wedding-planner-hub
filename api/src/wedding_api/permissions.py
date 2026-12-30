"""The Permission registry: the one code-level catalogue of what staff may be allowed to do.

Each entry has a name, a group, a plain-English description, who may grant it, whether it takes a
scope, and which Roles carry it by default. A later slice registers its own Permissions here with
`register(...)` and never touches the access check (`access.py`). There is deliberately no entry
for Super Admin Override: it is not a Permission and can't be held or granted (ADR-001, ADR-022).

A `household_scoped` Permission holds only for the Households within the person's reach (Spec 2.2,
#126): `access.may(user, name, household=H)` also asks whether H is reachable, and `access.reach(user,
name)` gives the reachable set as a query to join.

`grantable_by` lists the Roles that may grant it; empty means it is never granted (only the Super
Admin has it, implicitly). `default_roles` are the Roles that carry it with no grant. The Super
Admin holds every registered Permission without being listed anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass

SUPER_ADMIN = "super_admin"
ROLES = ("super_admin", "admin", "inviter", "coordinator")
ASSIGNABLE_ROLES = tuple(r for r in ROLES if r != SUPER_ADMIN)  # the Roles the app may give; the Super Admin comes from deployment configuration


@dataclass(frozen=True)
class Permission:
    name: str
    group: str
    description: str
    grantable_by: tuple[str, ...] = (SUPER_ADMIN,)
    takes_scope: bool = False
    default_roles: frozenset[str] = frozenset()
    household_scoped: bool = False  # holds only for the Households within the person's reach (access.py)


REGISTRY: dict[str, Permission] = {}


def register(
    name: str,
    group: str,
    description: str,
    grantable_by: tuple[str, ...] = (SUPER_ADMIN,),
    takes_scope: bool = False,
    default_roles: tuple[str, ...] = (),
    household_scoped: bool = False,
) -> Permission:
    if name in REGISTRY:
        raise ValueError(f"permission {name!r} is already registered")
    if "override" in name:
        raise ValueError("Super Admin Override is not a Permission and cannot be registered")
    bad = [r for r in (*grantable_by, *default_roles) if r not in ROLES]
    if bad or SUPER_ADMIN in default_roles:
        raise ValueError(f"unknown Role(s) for {name!r}: {bad or [SUPER_ADMIN]}")
    entry = Permission(name, group, description, tuple(grantable_by), takes_scope, frozenset(default_roles), household_scoped)
    REGISTRY[name] = entry
    return entry


# People
register("manage_people", "People", "Add people, set their Role and reporting Admin, deactivate and reactivate them.", grantable_by=())

register("manage_permissions", "People", "Grant and revoke Permissions, and see who holds what and the history.", grantable_by=())

# Settings: never granted, so only the Super Admin holds it (Spec 1.2)
register("manage_settings", "Settings", "Change the planning rules (Household Size Cap, Age Group bands, Invitation Quotas) and the Sending Account.", grantable_by=())

# Delete our details (Spec 4.1, #212): erasure has one final word, so it is never granted either
register("handle_deletion_requests", "Guests", "See, log and close Deletion Requests (a Household asking for its details to be deleted).", grantable_by=())

# Costs: never in any Role's default bundle
register("view_costs", "Costs", "See what the wedding costs.")
register("record_expenses", "Costs", "Record Expenses.")
register("set_bearing_side", "Costs", "Choose which Side bears a cost.")
register("view_settlement", "Costs", "See the Settlement between the Sides.")

# Sensitive access, granted one person at a time
register("bulk_send", "Messages", "Email Households in bulk from the Sending Account.", household_scoped=True)
register("approve_travel_stay", "Travel & Stay", "Approve or decline Assistance Requests.")
register("manage_setup", "Setup", "Maintain Places, Hotels and other setup; Schedule Changes are only proposed.")

# Setup decisions that stay the Super Admin's (Spec 3.1): never granted
register("set_ceremony_kind_city", "Setup", "Change a Ceremony Kind's default city (it pre-fills new Ceremonies only).", grantable_by=())
register("confirm_schedule_change", "Setup", "Confirm or decline Schedule Changes and remove Ceremonies (ADR-019).", grantable_by=())
register(
    "delete_ceremony_asset_files", "Setup",
    "Delete Ceremony Asset Files for good: the file is removed and links already sent stop working within the hour (Spec 3.2).",
    grantable_by=(),
)
register(
    "propose_schedule_change", "Setup", "Propose and withdraw Schedule Changes, and see the ones waiting.",
    default_roles=("admin",),
)
register(
    "manage_hot_periods", "Setup",
    "Add, change, switch off and delete Hot Periods: the times the app keeps itself ready (Spec 4.5).",
    default_roles=("admin",),
)
register("view_developer_docs", "Docs", "Read the developer manual, runbook and decision records on the docs site.")
register("view_health_notes", "Guests", "See Health Notes (every view is logged).")
register(
    "view_id_proofs", "Guests", "See ID Proofs for a booking, for all hotels or chosen hotels.",
    grantable_by=(SUPER_ADMIN, "admin"), takes_scope=True,
)
# Enter RSVPs: its Role defaults come from the stored rule (role_defaults.py), not from here. Household-scoped
# like Record Attendance (Spec 4.3, #199): both see and write RSVPs only for Households in reach.
register(
    "enter_rsvps", "RSVPs",
    "Record attendance, ages and Health Notes on a Household's behalf, and see its travel, stay and transfer answers"
    " (those within your reach).",
    household_scoped=True,
)
register(
    "record_attendance", "RSVPs", "See who is coming and record attendance on a Household's behalf (those within your reach).",
    default_roles=("admin", "inviter"), household_scoped=True,
)

register(
    "request_assistance", "RSVPs",
    "See travel, stay and transfer answers and their Assistance Requests (those within your reach).",
    default_roles=("admin",), household_scoped=True,
)

# Role-default abilities (stories 40-42); each later slice registers the ones it introduces.
register("view_staff_directory", "People", "See the staff directory (name, Role, who reports to whom).", default_roles=("admin",))
register(
    "manage_households", "Households", "Create and edit Households and Guests (those within your reach).",
    default_roles=("admin",), household_scoped=True,
)
register(
    "import_households", "Households", "Load Households and Guests from a spreadsheet.", default_roles=("admin",),
)
register(
    "manage_invitations", "Invitations", "Invite Households and Guests to Ceremonies and send Invitations (those within your reach).",
    default_roles=("admin",), household_scoped=True,
)
register("manage_bookings", "Travel & Stay", "Plan and mark Bookings.", default_roles=("admin",))
register(
    "manage_headcounts", "Headcounts",
    "Add Headcount Items to Ceremonies and see each one's Proposed Headcount (counts only).",
    default_roles=("admin",),
)
register("assign_coordinators", "Operations", "Assign Coordinators to Posts.", default_roles=("admin",))
register("propose_households", "Households", "Propose Households for approval.", default_roles=("inviter", "admin"))
# Planning (Spec 2.2, #127). Who they reach is proposal reach in access.py, not by Role name.
register(
    "accept_households", "Households",
    "Accept or reject the Proposed Households of the Inviters who report to you, and your own.",
    default_roles=("admin",),
)
register(
    "accept_for_anyone", "Households", "Accept or reject any Proposed Household, under any of its proposers.",
)
register(
    "send_to_circle", "Invitations", "Send Invitations personally to the Households within your reach.",
    default_roles=("inviter", "admin"), household_scoped=True,
)
register(
    "fix_contacts", "Households", "Correct the Contact details of a Household in your Circle.",
    default_roles=("inviter",), household_scoped=True,
)
# Household reach (Spec 2.2, #126): without it a person reaches only their Circle.
register(
    "reach_every_household", "Households", "See and act on every accepted Household, not only your Circle.",
    default_roles=("admin",),
)
# Circles and Proposers (Spec 2.2, #131): not Household-scoped (an Admin may put any accepted Household in any Circle).
register(
    "manage_circles", "Households",
    "Add Households to an Inviter's Circle, mark an Own Household, and change a Household's Proposer.",
    default_roles=("admin",),
)
# The Triage Inbox (Spec 5.3, #287): read and resolve Replies across the Inbox. Attaching and moving
# a Reply also need Manage Households within reach; opening its Household needs that reach too.
register(
    "handle_replies", "Households", "Read and resolve Replies in the Triage Inbox.",
    default_roles=("admin", "coordinator"),
)
register("view_day", "Operations", "See the day view for your Posts.", default_roles=("coordinator",))
register("record_ops_events", "Operations", "Record Ops Events.", default_roles=("coordinator",))
register("view_driver_details", "Operations", "See driver details.", default_roles=("coordinator",))

# Guests' languages (Spec 4.2). Edit Translations: every staff Role by default, but the stored rule
# decides (role_defaults.py), so the Super Admin can take a Role out. Legal wording needs the second.
register(
    "edit_translations", "Guests' languages",
    "Correct the Kannada, Tamil and Hindi wording of the pages and messages Guests read.",
    default_roles=("admin", "inviter", "coordinator"),
)
register(
    "edit_legal_translations", "Guests' languages",
    "Correct the translated wording of the Privacy Notice and consents.",
)
