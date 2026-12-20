"""Invitation Quotas: a Default Quota per proposing Role and a person's own Quota (Spec 1.2, #137).

Revision ID: 0009
Revises: 0008

Additive only (new tables), so the previous API version still works. `default_quotas` has one row per
proposing Role (Super Admin, Admin, Inviter), 20 Households each (ADR-009's "you get 20
invitations"), inserted here so every environment has them. `person_quotas` holds at most one own
Quota per person; clearing deletes the row (the settings history keeps the record).
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE default_quotas (
            role text PRIMARY KEY CHECK (role IN ('super_admin', 'admin', 'inviter')),
            quota integer NOT NULL DEFAULT 20 CHECK (quota BETWEEN 0 AND 1000),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES users (id)
        );
        INSERT INTO default_quotas (role) VALUES ('super_admin'), ('admin'), ('inviter');

        CREATE TABLE person_quotas (
            user_id uuid PRIMARY KEY REFERENCES users (id),
            quota integer NOT NULL CHECK (quota BETWEEN 0 AND 1000),
            set_by uuid NOT NULL REFERENCES users (id),
            set_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )
