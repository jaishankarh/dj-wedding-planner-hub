"""The Help Number (Spec 5.1, #273).

Revision ID: 0017
Revises: 0016

Additive only, so the previous API version still works. `help_number` is one row (like
`planning_settings`), inserted empty so every environment has it without seeding: the name and
phone (E.164) of the person Guests call when they can't get in, both or neither. Its changes go
into Spec 1.2's `settings_history`, which gains `old_text` and `new_text` for settings that are
text rather than numbers (the existing integer columns stay as they are).
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE help_number (
            id smallint PRIMARY KEY CHECK (id = 1),
            name text CHECK (char_length(name) BETWEEN 1 AND 80),
            phone text CHECK (phone ~ '^\\+[1-9][0-9]{7,14}$'),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES users (id),
            CHECK ((name IS NULL) = (phone IS NULL))
        );
        INSERT INTO help_number (id) VALUES (1);

        ALTER TABLE settings_history ADD COLUMN old_text text, ADD COLUMN new_text text;
        """
    )
