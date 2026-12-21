"""The record of Contact corrections (Spec 2.2, #130).

Revision ID: 0019
Revises: 0018

Additive only, so the previous API version still works.

- `contact_corrections`: one row for every Contact an Inviter fixes, adds or removes through their
  Circle: the Household, the Contact, who, the old value, the new value and when. Admins and the
  Super Admin read it on the Household. It holds the personal value itself (that is its job), so
  it is read through the access check only and is never written to a log line.
"""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE contact_corrections (
            id uuid PRIMARY KEY,
            seq bigint GENERATED ALWAYS AS IDENTITY,
            household_id uuid NOT NULL REFERENCES households (id),
            contact_id uuid NOT NULL REFERENCES contacts (id),
            kind text NOT NULL CHECK (kind IN ('phone', 'email', 'postal')),
            action text NOT NULL CHECK (action IN ('fixed', 'added', 'removed', 'changed')),
            actor_id uuid NOT NULL REFERENCES users (id),
            old_value jsonb,
            new_value jsonb,
            at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX contact_corrections_newest ON contact_corrections (household_id, seq DESC);
        """
    )
