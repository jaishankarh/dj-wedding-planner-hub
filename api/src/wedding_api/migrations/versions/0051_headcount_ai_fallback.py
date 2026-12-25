"""The Super Admin's Headcount AI fallback switch (Spec 6c.1, #310; ADR-018).

Revision ID: 0051
Revises: 0050

Expand only (a column with a default), so the previous API version still works. Off until the Super
Admin switches it on: only then may the de-identified aggregates go to a model outside India. Changes
are recorded in `settings_history`.
"""

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute("ALTER TABLE headcount_rates ADD COLUMN ai_fallback boolean NOT NULL DEFAULT false;")
