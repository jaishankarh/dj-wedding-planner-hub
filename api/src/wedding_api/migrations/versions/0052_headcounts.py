"""Headcounts and their change log (Spec 6c.1, #317).

Revision ID: 0052
Revises: 0051

Expand only (two new tables), so the previous API version still works. `headcounts` holds one row per
Headcount Item once someone has saved a number; `headcount_changes` is append-only, from the first
finalizing on. Counts and staff ids and notes only, no Guest or Household data, so no eraser (#213).
"""

from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE headcounts (
            item_id uuid PRIMARY KEY REFERENCES headcount_items (id),
            state text NOT NULL CHECK (state IN ('proposed', 'finalized')),
            number integer NOT NULL CHECK (number >= 0),
            split jsonb NOT NULL,
            finalized_by uuid REFERENCES users (id),
            finalized_at timestamptz,
            CONSTRAINT headcounts_finalized_by_someone CHECK (state <> 'finalized' OR (finalized_by IS NOT NULL AND finalized_at IS NOT NULL))
        );
        CREATE TABLE headcount_changes (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            item_id uuid NOT NULL REFERENCES headcount_items (id),
            actor_id uuid NOT NULL REFERENCES users (id),
            from_value jsonb,
            to_value jsonb NOT NULL,
            note text CHECK (length(note) BETWEEN 1 AND 200),
            at timestamptz NOT NULL
        );
        CREATE INDEX headcount_changes_item ON headcount_changes (item_id, id);
        """
    )
