"""Bulk invite previews (Spec 3.3, #173).

Revision ID: 0024
Revises: 0023

Additive only (a new table), so the previous API version still works.

- `invitation_previews`: one row per bulk invite or uninvite preview, its id the `preview_token`.
  It keeps who made it, the Ceremony, the action, the filters as given and the Households it would
  change, so apply can check the set is still the same (`409 preview_stale` otherwise) and change
  exactly those. `applied_at` makes a token single-use. Holds ids and filter values only.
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
        CREATE TABLE invitation_previews (
            id uuid PRIMARY KEY,
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            actor_id uuid NOT NULL REFERENCES users (id),
            action text NOT NULL CHECK (action IN ('invite', 'end')),
            filters jsonb NOT NULL DEFAULT '{}',
            household_ids uuid[] NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            applied_at timestamptz
        );
        """
    )
