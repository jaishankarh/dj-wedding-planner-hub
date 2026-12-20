"""Super Admin planning settings and their history (Spec 1.2, #132).

Revision ID: 0006
Revises: 0005

Additive only (new tables), so the previous API version still works. `planning_settings` is one
row holding the planning rules, inserted here with its defaults so every environment (production
included) has them without seeding. `settings_history` is append-only: one row per changed value,
never updated or deleted. Later tickets add columns (Age Group bands) and tables (Quotas).
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE planning_settings (
            id smallint PRIMARY KEY CHECK (id = 1),
            household_size_cap integer NOT NULL DEFAULT 8 CHECK (household_size_cap BETWEEN 1 AND 50),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES users (id)
        );
        INSERT INTO planning_settings (id) VALUES (1);

        CREATE TABLE settings_history (
            id bigserial PRIMARY KEY,
            setting text NOT NULL,
            person_id uuid REFERENCES users (id),
            old_value integer,
            new_value integer,
            changed_by uuid NOT NULL REFERENCES users (id),
            changed_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX settings_history_newest ON settings_history (changed_at DESC, id DESC);
        """
    )
