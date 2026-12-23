"""Bulk Runs (Spec 4.5, #191).

Revision ID: 0045
Revises: 0044

Expand only, so the previous API version still works: two new tables, two nullable columns on
`invitation_dispatches`, one more allowed status (`cancelled`: a queued Bulk email withdrawn before it
went) on the two Dispatch status constraints, and an index for Spec 4.5's delivery events (#192).

- `bulk_runs`: who started it and when, the filters (ids and enums only), the counts and Sending
  Account at the time, its Hot Period, and when and by whom it was cancelled.
- `bulk_previews`: what a preview showed (the email Contacts it would send to), so Confirm sends
  exactly that or is refused, and a repeated Confirm makes no second run.
- `invitation_dispatches.bulk_run_id`, `.email_id`: the run, and the queued email that carries it.
"""

from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

phase = "expand"

_STATUSES = "('opened', 'not_sent', 'queued', 'handed_over', 'delivered', 'bounced', 'complained', 'failed', 'cancelled')"


def upgrade(app_env: str) -> None:
    op.execute(
        f"""
        CREATE TABLE bulk_runs (
            id uuid PRIMARY KEY,
            started_by uuid NOT NULL REFERENCES users (id),
            started_at timestamptz NOT NULL,
            filters jsonb NOT NULL,
            households integer NOT NULL,
            emails integer NOT NULL,
            no_email integer NOT NULL,
            unusable integer NOT NULL,
            sending_account text NOT NULL CHECK (sending_account IN ('wedding_domain', 'gmail')),
            hot_period_id uuid,  -- no foreign key: an Admin may delete the Hot Period
            cancelled_at timestamptz,
            cancelled_by uuid REFERENCES users (id)
        );
        CREATE INDEX bulk_runs_by_start ON bulk_runs (started_at DESC);
        CREATE TABLE bulk_previews (
            id uuid PRIMARY KEY,
            actor_id uuid NOT NULL REFERENCES users (id),
            filters jsonb NOT NULL,
            contact_ids uuid[] NOT NULL,
            created_at timestamptz NOT NULL,
            bulk_run_id uuid REFERENCES bulk_runs (id)
        );
        ALTER TABLE invitation_dispatches
            ADD COLUMN bulk_run_id uuid REFERENCES bulk_runs (id),
            ADD COLUMN email_id uuid REFERENCES emails (id),
            DROP CONSTRAINT invitation_dispatches_status_check,
            ADD CONSTRAINT invitation_dispatches_status_check CHECK (status IN {_STATUSES});
        ALTER TABLE dispatch_status_events
            DROP CONSTRAINT dispatch_status_events_status_check,
            ADD CONSTRAINT dispatch_status_events_status_check CHECK (status IN {_STATUSES});
        CREATE INDEX invitation_dispatches_bulk_run ON invitation_dispatches (bulk_run_id) WHERE bulk_run_id IS NOT NULL;
        CREATE INDEX invitation_dispatches_email ON invitation_dispatches (email_id) WHERE email_id IS NOT NULL;
        CREATE INDEX emails_provider_message ON emails (provider, provider_message_id) WHERE provider_message_id IS NOT NULL;
        """
    )
