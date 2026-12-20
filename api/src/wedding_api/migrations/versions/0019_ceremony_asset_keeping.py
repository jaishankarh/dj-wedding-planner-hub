"""Keeping Ceremony Assets right (Spec 3.2, #179).

Revision ID: 0019
Revises: 0018

Additive only (new nullable or defaulted columns and one partial unique index), so the previous API version
still works: it neither reads nor writes them. `language` is `en`, `kn`, `ta` or `hi`; NULL means any language.
`position` orders assets within a Ceremony. `shared_by_default` marks the asset the send screens pre-select;
the partial unique index lets at most one asset per Ceremony and language hold it (any language counts as its
own value, `any`). `retired_at` hides an asset from every picker while its address keeps serving; `deleted_at`
records that the file was removed for good (a deleted asset is also retired and can't be restored).
"""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE ceremony_assets
            ADD COLUMN language text CHECK (language IS NULL OR language IN ('en', 'kn', 'ta', 'hi')),
            ADD COLUMN position integer NOT NULL DEFAULT 0,
            ADD COLUMN shared_by_default boolean NOT NULL DEFAULT false,
            ADD COLUMN retired_at timestamptz,
            ADD COLUMN retired_by uuid REFERENCES users (id),
            ADD COLUMN deleted_at timestamptz,
            ADD COLUMN deleted_by uuid REFERENCES users (id),
            ADD CONSTRAINT ceremony_assets_deleted_is_retired CHECK (deleted_at IS NULL OR retired_at IS NOT NULL),
            ADD CONSTRAINT ceremony_assets_shared_is_current CHECK (NOT shared_by_default OR retired_at IS NULL);
        CREATE UNIQUE INDEX ceremony_assets_one_shared_per_language
            ON ceremony_assets (ceremony_id, COALESCE(language, 'any')) WHERE shared_by_default;
        """
    )
