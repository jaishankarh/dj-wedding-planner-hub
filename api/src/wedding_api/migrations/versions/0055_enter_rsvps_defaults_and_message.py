"""Enter RSVPs for Admins and Inviters by default, and attendance heard by message (Spec 4.3, #199).

Revision ID: 0055
Revises: 0054

Expand only, so the previous API version still works.

- `attendance.how` and `household_history.how` also take `message` (a member of staff was told by
  message). The previous version shows any `how` it doesn't know as its code.
- ADR-022 (amended 2026-12-20): Enter RSVPs is a Role default for Admins and Inviters. A data change
  to the one rules row, only while the Super Admin has never saved those rules (`updated_by` is
  still null), so a choice of theirs is never overwritten, "nobody" included. No history of the rules
  is kept and `updated_by` covers the Role defaults and who may ask alike, so a change to either
  leaves the default as it stands; they can tick the Roles themselves.
"""

from alembic import op

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE attendance
            DROP CONSTRAINT attendance_how_check,
            ADD CONSTRAINT attendance_how_check CHECK (how IN ('app', 'phone', 'in_person', 'family_list', 'message'));
        ALTER TABLE household_history
            DROP CONSTRAINT household_history_how_check,
            ADD CONSTRAINT household_history_how_check CHECK (how IN ('app', 'phone', 'in_person', 'family_list', 'message'));

        UPDATE enter_rsvps_rules SET default_roles = '{admin,inviter}', updated_at = now()
         WHERE id = 1 AND default_roles = '{}' AND updated_by IS NULL;
        """
    )
