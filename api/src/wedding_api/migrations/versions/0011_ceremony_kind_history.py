"""Ceremony Kind history: every change to a Kind's default city (Spec 3.1, #182).

Revision ID: 0011
Revises: 0010

Additive only (a new table), so the previous API version still works. Append-only: never updated
or deleted. A change to a Kind's default city pre-fills new Ceremonies only; no Ceremony moves.
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE ceremony_kind_history (
            id bigserial PRIMARY KEY,
            kind text NOT NULL REFERENCES ceremony_kinds (key),
            old_city text NOT NULL,
            new_city text NOT NULL,
            changed_by uuid NOT NULL REFERENCES users (id),
            changed_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )
