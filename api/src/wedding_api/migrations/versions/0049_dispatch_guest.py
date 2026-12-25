"""The member a Bulk Invitation was for (Spec #383, #385).

Revision ID: 0049
Revises: 0048

Expand only, so the previous API version still works: two nullable columns it neither reads nor writes.

- `invitation_dispatches.guest_id`: the Guest whose Guest Link the Dispatch carries; null for a
  Household Link.
- `bulk_previews.recipients`: what a preview showed, as `household:contact:guest`, so Confirm is
  refused when an address would now get another kind of link.
"""

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE invitation_dispatches ADD COLUMN guest_id uuid REFERENCES guests (id);
        ALTER TABLE bulk_previews ADD COLUMN recipients text[];
        """
    )
