"""Environment marker: one row naming the environment this database belongs to.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE environment_marker (
            id smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
            environment text NOT NULL CHECK (environment IN ('dev', 'staging', 'production')),
            initialised_at timestamptz NOT NULL DEFAULT now(),
            seeded_at timestamptz
        )
        """
    )
    op.get_bind().execute(
        sa.text("INSERT INTO environment_marker (environment) VALUES (:env)"), {"env": app_env}
    )
