"""Invitations (Spec 3.3, #169): who is asked to which Ceremony.

Revision ID: 0024
Revises: 0023

Additive only (new tables), so the previous API version still works.

- `household_invitations`: a whole Household asked to one Ceremony. `how` is how it was made: in
  the app, by a bulk invite, by a Default Invitation or by a Bulk Import. At most one live row per
  Household and Ceremony; ending one sets `ended_at` and `ended_by` and keeps the row, so the
  history and Override targets can refer to it and inviting again makes a new row.
- `invitation_exclusions` (#171): one Guest left out of one Household Invitation. At most one live
  row per Guest and Household Invitation; ending the Household Invitation ends its Exclusions.
- `individual_invitations` (#172): one named Guest asked to one Ceremony without the rest of the
  Household. At most one live row per Guest and Ceremony; ending keeps the row.
- `invitation_reviews` (#171): an Admin has looked at a Guest added after a Household Invitation
  with Exclusions ("added after the Invitation" is worked out on read; this row clears it).

The Invitations module (`invitations.py`) is the only writer, and its resolver the only reader that
decides who is invited.
"""

from alembic import op

revision = "0024"
down_revision = "0023"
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

        CREATE TABLE invitation_exclusions (
            id uuid PRIMARY KEY,
            household_invitation_id uuid NOT NULL REFERENCES household_invitations (id),
            guest_id uuid NOT NULL REFERENCES guests (id),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            ended_at timestamptz,
            ended_by uuid REFERENCES users (id),
            CHECK (ended_by IS NULL OR ended_at IS NOT NULL)
        );
        CREATE UNIQUE INDEX invitation_exclusions_one_live ON invitation_exclusions (household_invitation_id, guest_id)
            WHERE ended_at IS NULL;

        CREATE TABLE individual_invitations (
            id uuid PRIMARY KEY,
            guest_id uuid NOT NULL REFERENCES guests (id),
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            ended_at timestamptz,
            ended_by uuid REFERENCES users (id),
            CHECK (ended_by IS NULL OR ended_at IS NOT NULL)
        );
        CREATE UNIQUE INDEX individual_invitations_one_live ON individual_invitations (guest_id, ceremony_id) WHERE ended_at IS NULL;
        CREATE INDEX individual_invitations_ceremony ON individual_invitations (ceremony_id) WHERE ended_at IS NULL;

        CREATE TABLE invitation_reviews (
            id uuid PRIMARY KEY,
            household_invitation_id uuid NOT NULL REFERENCES household_invitations (id),
            guest_id uuid NOT NULL REFERENCES guests (id),
            reviewed_by uuid REFERENCES users (id),
            reviewed_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (household_invitation_id, guest_id)
        );
        """
    )
