"""The Headcount baseline's rates (Spec 6c.1, #304).

Revision ID: 0050
Revises: 0049

Expand only (a new table), so the previous API version still works. One row, as whole percents, inserted
here with the defaults so every environment (production included) has them without seeding. Changes are
recorded in `settings_history`.
"""

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE headcount_rates (
            id smallint PRIMARY KEY CHECK (id = 1),
            answered_elsewhere integer NOT NULL DEFAULT 90 CHECK (answered_elsewhere BETWEEN 0 AND 100),
            local_silent integer NOT NULL DEFAULT 60 CHECK (local_silent BETWEEN 0 AND 100),
            out_of_town_silent integer NOT NULL DEFAULT 35 CHECK (out_of_town_silent BETWEEN 0 AND 100),
            updated_by uuid REFERENCES users (id),
            updated_at timestamptz
        );
        INSERT INTO headcount_rates (id) VALUES (1);
        """
    )
