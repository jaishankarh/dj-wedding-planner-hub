"""Invitations (Spec 3.3, #169): who is asked to which Ceremony.

Revision ID: 0020
Revises: 0019

Additive only (new tables), so the previous API version still works.

- `household_invitations`: a whole Household asked to one Ceremony. `how` is how it was made: in
  the app, by a bulk invite, by a Default Invitation or by a Bulk Import. At most one live row per
  Household and Ceremony; ending one sets `ended_at` and `ended_by` and keeps the row, so the
  history and Override targets can refer to it and inviting again makes a new row.

The Invitations module (`invitations.py`) is the only writer, and its resolver the only reader that
decides who is invited.
"""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE household_invitations (
            id uuid PRIMARY KEY,
            household_id uuid NOT NULL REFERENCES households (id),
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            how text NOT NULL DEFAULT 'app' CHECK (how IN ('app', 'bulk', 'default_invitation', 'bulk_import')),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            ended_at timestamptz,
            ended_by uuid REFERENCES users (id),
            CHECK (ended_by IS NULL OR ended_at IS NOT NULL)
        );
        CREATE UNIQUE INDEX household_invitations_one_live ON household_invitations (household_id, ceremony_id)
            WHERE ended_at IS NULL;
        CREATE INDEX household_invitations_ceremony ON household_invitations (ceremony_id) WHERE ended_at IS NULL;
        """
    )
