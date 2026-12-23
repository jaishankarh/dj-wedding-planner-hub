"""Unsubscribed email Contacts (ADR-029, 2026-12-23).

Revision ID: 0048
Revises: 0047

Expand only, so the previous API version still works: `contacts.bounce_state` also takes
`unsubscribed` (SES says the person stopped Bulk email). The previous version reads any state but
`none` as "leave this address out of Bulk", which is right for it too.
"""

from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE contacts
            DROP CONSTRAINT contacts_bounce_state_check,
            ADD CONSTRAINT contacts_bounce_state_check
                CHECK (bounce_state IN ('none', 'bouncing', 'complained', 'unsubscribed'));
        """
    )
