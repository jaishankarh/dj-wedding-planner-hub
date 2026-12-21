"""Ceremony names registered for translation (Spec 4.2, #170).

Revision ID: 0021
Revises: 0020

From this Release, adding or renaming a Ceremony registers its name with the translation layer
(`translation_sources`, origin `ceremony`, key `ceremony.<id>.name`) and translates it on save. This
registers the Ceremonies made before that, so the next catalogue sync (`translate-catalogue`, a deploy
step) translates their names. Data only, additive and idempotent: the previous API version never reads
these rows, and a removed Ceremony is left out. The note matches `translations.OWNER_NOTES`.
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        INSERT INTO translation_sources (key, english, note, origin, owner_id)
        SELECT 'ceremony.' || c.id || '.name', c.name,
               'Name of a Ceremony, written by an Admin; shown to Guests on their links and in messages',
               'ceremony', c.id
        FROM ceremonies c
        WHERE c.removed_at IS NULL
        ON CONFLICT (key) DO NOTHING
        """
    )
