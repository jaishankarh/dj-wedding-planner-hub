"""Consent at the point of use on links (Spec 4.1, #210; ADR-023, ADR-024).

Revision ID: 0050
Revises: 0049

Expand only:

- `health_notes.entered_by` may be null: a note added on a link has no staff User. The previous API
  version writes only staff entries (with a User), and its reads join `users`, so after a rollback a
  note added on a link is not listed to staff until the new version is back.
- `consents.withdrawn_via`: on which link (or by staff) a Consent was taken back or replaced.
"""

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE health_notes ALTER COLUMN entered_by DROP NOT NULL;
        ALTER TABLE consents
            ADD COLUMN withdrawn_via text CHECK (withdrawn_via IN ('household_link', 'guest_link', 'card_qr', 'staff'));
        """
    )
