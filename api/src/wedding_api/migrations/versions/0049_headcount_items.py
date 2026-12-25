"""Headcount Items (Spec 6c.1, #300).

Revision ID: 0049
Revises: 0048

Expand only (a new table), so the previous API version still works. One row per thing counted per
person for a Ceremony; removal is a mark (`removed_at`), never a delete. It holds no Guest or
Household data, so it registers no eraser with #213.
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
        CREATE TABLE headcount_items (
            id uuid PRIMARY KEY,
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            kind text NOT NULL CHECK (kind IN ('meals', 'seats', 'return_gifts', 'other')),
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 80),
            include_infants boolean NOT NULL DEFAULT false,
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL,
            removed_by uuid REFERENCES users (id),
            removed_at timestamptz,
            CONSTRAINT headcount_items_meals_no_infants CHECK (kind <> 'meals' OR NOT include_infants)
        );
        CREATE INDEX headcount_items_ceremony ON headcount_items (ceremony_id) WHERE removed_at IS NULL;
        """
    )
