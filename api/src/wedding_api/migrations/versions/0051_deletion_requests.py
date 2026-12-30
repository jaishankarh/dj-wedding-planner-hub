"""Deletion Requests (Spec 4.1, #212): a Household asking for its details to be deleted.

Revision ID: 0051
Revises: 0050

Expand only: a new table. One row per request, kept whatever its outcome (Erasure, #213, keeps it
too). `requested_by` is the staff User who logged it, and null for one asked on the Household Link;
`decided_by` is null when the Household cancelled it on its link. `note` is the Super Admin's, for
staff only and never logged. At most one request per Household is open.
"""

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE deletion_requests (
            id uuid PRIMARY KEY,
            household_id uuid NOT NULL REFERENCES households (id),
            via text NOT NULL CHECK (via IN ('household_link', 'phone', 'family_mailbox', 'in_person')),
            requested_by uuid REFERENCES users (id),
            requested_at timestamptz NOT NULL,
            status text NOT NULL DEFAULT 'requested'
                CHECK (status IN ('requested', 'cancelled', 'carried_out', 'closed')),
            decided_by uuid REFERENCES users (id),
            decided_at timestamptz,
            note text CHECK (length(note) <= 500),
            CONSTRAINT deletion_requests_who CHECK ((via = 'household_link') = (requested_by IS NULL)),
            CONSTRAINT deletion_requests_decided CHECK ((status = 'requested') = (decided_at IS NULL))
        );
        CREATE UNIQUE INDEX deletion_requests_one_open ON deletion_requests (household_id) WHERE status = 'requested';
        CREATE INDEX deletion_requests_household ON deletion_requests (household_id);
        """
    )
