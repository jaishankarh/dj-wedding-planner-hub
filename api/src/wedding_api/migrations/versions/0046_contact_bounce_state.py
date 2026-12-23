"""Bouncing and complained email Contacts (Spec 4.5, #192).

Revision ID: 0046
Revises: 0045

Expand only, so the previous API version still works: two columns on `contacts`, both with a default
or nullable, which it neither reads nor writes.

- `contacts.bounce_state`: `none`, `bouncing` (SES reported a permanent bounce) or `complained` (marked
  as spam). It belongs to the address: correcting an address makes another Contact, which starts `none`.
- `contacts.bounce_state_at`: when it was set.
"""

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE contacts
            ADD COLUMN bounce_state text NOT NULL DEFAULT 'none' CHECK (bounce_state IN ('none', 'bouncing', 'complained')),
            ADD COLUMN bounce_state_at timestamptz;
        """
    )
