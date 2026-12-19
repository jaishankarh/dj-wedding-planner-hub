"""People and Permissions: reporting Admin on users, and the grants table (Spec 1.1, #81).

Revision ID: 0003
Revises: 0002

The first migration of Spec 1.1 (0004 adds grant history, 0005 the Enter RSVPs tables).
Additive only: a nullable column and a new table, so the previous API version still works.
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    # The Admin an Inviter reports to (Inviters only; the rule is enforced by the People endpoints).
    op.execute("ALTER TABLE users ADD COLUMN reports_to uuid REFERENCES users (id)")
    # Individually granted Permissions. Revoking sets revoked_*; a row is never deleted, so the
    # history survives. `scope` is null (unscoped) or JSON: "all" or a list of opaque identifiers.
    op.execute(
        """
        CREATE TABLE grants (
            id uuid PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES users (id),
            permission text NOT NULL,
            scope jsonb,
            grantor_id uuid NOT NULL REFERENCES users (id),
            note text,
            source text NOT NULL DEFAULT 'direct' CHECK (source IN ('direct', 'request')),
            granted_at timestamptz NOT NULL DEFAULT now(),
            revoked_at timestamptz,
            revoked_by uuid REFERENCES users (id)
        );
        CREATE INDEX grants_live ON grants (user_id, permission) WHERE revoked_at IS NULL;
        """
    )
