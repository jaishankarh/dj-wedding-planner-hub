"""External Links: a Photo Album and a Live Stream link per Ceremony (Spec 3.2, #180).

Revision ID: 0026
Revises: 0025

Additive only (a new table), so the previous API version still works. At most one link per Ceremony
and kind (the primary key). The address is an absolute `https` address of at most 2,000 characters;
the app stores it and never fetches it. Kinds are text keys with a check constraint so a later
expand migration can extend them.
"""

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE ceremony_external_links (
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            kind text NOT NULL CHECK (kind IN ('photo_album', 'live_stream')),
            url text NOT NULL CHECK (url LIKE 'https://%' AND char_length(url) <= 2000),
            set_by uuid NOT NULL REFERENCES users (id),
            set_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (ceremony_id, kind)
        );
        """
    )
