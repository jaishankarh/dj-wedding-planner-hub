"""Grant history details: a revocation note, the request a grant came from, one live grant each (Spec 1.1, #84).

Revision ID: 0004
Revises: 0003

Additive only (two nullable columns and an index), so the previous API version still works.
`request_id` is the Enter RSVPs request an approval granted from (ticket #86 creates that table
and may add the foreign key); it stays null for a direct grant.
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE grants ADD COLUMN revoke_note text;
        ALTER TABLE grants ADD COLUMN request_id uuid;
        -- One live grant of a Permission per person; a revoked one stays as history.
        CREATE UNIQUE INDEX grants_one_live ON grants (user_id, permission) WHERE revoked_at IS NULL;
        """
    )
