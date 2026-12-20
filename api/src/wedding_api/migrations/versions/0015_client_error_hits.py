"""Client error report rate-limit hits (Spec 0.2, #149).

Revision ID: 0015
Revises: 0014

Additive only (one new table), so the previous API version still works. One row per report to
`POST /api/client-errors`, counted per client address like `code_request_hits`; only an HMAC of
the address is stored, and rows older than the window are deleted as new ones are written.
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE client_error_hits (
            id bigserial PRIMARY KEY,
            key_hash text NOT NULL,
            hit_at timestamptz NOT NULL
        );
        CREATE INDEX client_error_hits_key ON client_error_hits (key_hash, hit_at);
        """
    )
