"""Invitation Message wording versions (Spec 4.4, #219).

Revision ID: 0049
Revises: 0048

Expand only: a new table the previous API version never reads. Each row is one version of the wording
staff saved: `wording` holds the English of the fields that differ from the Catalogue's.
"""

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE invitation_wording_versions (
            number integer PRIMARY KEY,
            version text NOT NULL UNIQUE,
            wording jsonb NOT NULL,
            saved_by uuid NOT NULL REFERENCES users (id),
            saved_at timestamptz NOT NULL
        );
        """
    )
