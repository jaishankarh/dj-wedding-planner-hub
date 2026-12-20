"""Ceremony Kinds and Ceremonies (Spec 3.1, #181).

Revision ID: 0010
Revises: 0009

Additive only (new tables), so the previous API version still works. `ceremony_kinds` is the fixed
pair from the glossary, inserted here so every environment (production included) has them; only a
Kind's default city ever changes. A Ceremony's schedule is its date, start time, venue and city:
a null date is Date to be announced, a null venue is Venue to be announced, and a start time needs
a date. Dates are local calendar dates in India; times are Indian Standard Time with no zone.
Kinds are text keys with a check constraint so a later expand migration can extend them.
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE ceremony_kinds (
            key text PRIMARY KEY CHECK (key IN ('marriage', 'reception_party')),
            label text NOT NULL,
            default_city text NOT NULL CHECK (char_length(default_city) BETWEEN 1 AND 60),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES users (id)
        );
        INSERT INTO ceremony_kinds (key, label, default_city) VALUES
            ('marriage', 'Marriage', 'Bengaluru'),
            ('reception_party', 'Reception & Party', 'Puducherry');

        CREATE TABLE ceremonies (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
            kind text NOT NULL REFERENCES ceremony_kinds (key),
            city text NOT NULL CHECK (char_length(city) BETWEEN 1 AND 60),
            date date,
            start_time time,
            venue text CHECK (venue IS NULL OR char_length(venue) BETWEEN 1 AND 120),
            created_by uuid NOT NULL REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            removed_at timestamptz,
            removed_by uuid REFERENCES users (id),
            CHECK (start_time IS NULL OR date IS NOT NULL),
            CHECK ((removed_at IS NULL) = (removed_by IS NULL))
        );
        CREATE INDEX ceremonies_programme ON ceremonies (date, start_time) WHERE removed_at IS NULL;
        """
    )
