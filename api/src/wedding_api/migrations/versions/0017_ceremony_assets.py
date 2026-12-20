"""Ceremony Assets (Spec 3.2, #178).

Revision ID: 0017
Revises: 0016

Additive only (a new table), so the previous API version still works. An asset is a file in the
public bucket under `ceremony-assets/<128-bit random id>/<ascii-safe name>`: that key is unique and
never reused. `size_bytes` is the size the uploader declared at the start; the confirm step checks
the stored object against it. `original_file_name` and `label` are staff-only. Status is text with a
check constraint so a later expand migration can extend it. Rows for failed uploads stay (with the
reason code) until staff remove them.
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
        CREATE TABLE ceremony_assets (
            id uuid PRIMARY KEY,
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            kind text NOT NULL CHECK (kind IN ('card', 'image', 'video')),
            label text NOT NULL CHECK (char_length(label) BETWEEN 1 AND 80),
            status text NOT NULL DEFAULT 'uploading' CHECK (status IN ('uploading', 'ready', 'failed')),
            failure_code text,
            storage_key text NOT NULL UNIQUE,
            content_type text NOT NULL,
            size_bytes bigint NOT NULL CHECK (size_bytes > 0),
            original_file_name text NOT NULL CHECK (char_length(original_file_name) BETWEEN 1 AND 200),
            uploaded_by uuid NOT NULL REFERENCES users (id),
            uploaded_at timestamptz NOT NULL DEFAULT now(),
            confirmed_at timestamptz,
            CHECK ((status = 'failed') = (failure_code IS NOT NULL))
        );
        CREATE INDEX ceremony_assets_by_ceremony ON ceremony_assets (ceremony_id, uploaded_at);
        """
    )
