"""Enter RSVPs rules and requests (Spec 1.1, #86).

Revision ID: 0005
Revises: 0004

Additive only (new tables and a foreign key on a column that is null in every existing row), so the
previous API version still works. `enter_rsvps_rules` is one row: which Roles hold Enter RSVPs by
default (initially none) and which Roles may ask for it (initially Admins and Inviters); named
people who may ask are rows in `enter_rsvps_requester_people`. A request is never deleted: its
decision stays as history, and an approved one is what `grants.request_id` points to.
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE enter_rsvps_rules (
            id smallint PRIMARY KEY CHECK (id = 1),
            default_roles text[] NOT NULL DEFAULT '{}',
            requester_roles text[] NOT NULL DEFAULT '{admin,inviter}',
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES users (id)
        );
        INSERT INTO enter_rsvps_rules (id) VALUES (1);

        CREATE TABLE enter_rsvps_requester_people (
            user_id uuid PRIMARY KEY REFERENCES users (id)
        );

        CREATE TABLE enter_rsvps_requests (
            id uuid PRIMARY KEY,
            requester_id uuid NOT NULL REFERENCES users (id),
            reason text NOT NULL,
            status text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested', 'approved', 'declined')),
            requested_at timestamptz NOT NULL DEFAULT now(),
            decided_by uuid REFERENCES users (id),
            decided_at timestamptz,
            decision_note text
        );
        -- One pending request per person, whatever races.
        CREATE UNIQUE INDEX enter_rsvps_one_pending ON enter_rsvps_requests (requester_id) WHERE status = 'requested';

        ALTER TABLE grants ADD CONSTRAINT grants_request_fk FOREIGN KEY (request_id) REFERENCES enter_rsvps_requests (id);
        """
    )
