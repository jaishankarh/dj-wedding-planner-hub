"""Guardian consent before a minor's details (Spec 4.1, #211; ADR-023).

Revision ID: 0053
Revises: 0052

Expand only:

- `guests.minor_age_erased`: a child whose birth date or age was erased with their guardian consent
  is still a child (otherwise a Guest with no age counts as an Adult). Cleared when an age is entered.
  The previous API version ignores it, so after a rollback such a child shows as an Adult.
- one live guardian consent per child and wording version.
"""

from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE guests ADD COLUMN minor_age_erased boolean NOT NULL DEFAULT false;
        CREATE UNIQUE INDEX consents_one_live_guardian ON consents (subject_guest_id, wording_version)
            WHERE kind = 'guardian' AND withdrawn_at IS NULL;
        """
    )
