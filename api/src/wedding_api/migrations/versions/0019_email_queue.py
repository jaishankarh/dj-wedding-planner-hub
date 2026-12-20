"""The Email Queue (Spec 4.5, #189): a queued email holds a message reference, never a body.

Revision ID: 0019
Revises: 0017

(Re-parented onto 0018 when Hot Periods merges.)

Additive only (two nullable columns and two partial indexes), so the previous API version still works:
it never queues, and a queued row is one it ignores.

- `emails.message_kind` and `emails.message_id`: the message reference of a queued email (what kind of
  message and which record it is about). The kind's renderer builds the subject and text when the email is
  handed over, so no rendered body and no Magic Link token is ever stored. Rows written by `submit` with
  a ready message (sign-in codes) leave both empty.
- `emails_waiting`: the worker's oldest-first read of the queue. `emails_handed_over_recently`: the
  rolling 24-hour count against the daily budget (`sending_account_settings.daily_budget`, from 0017).
"""

from alembic import op

revision = "0019"
down_revision = "0017"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE emails ADD COLUMN message_kind text, ADD COLUMN message_id text;
        CREATE INDEX emails_waiting ON emails (seq) WHERE status = 'queued';
        CREATE INDEX emails_handed_over_recently ON emails (handed_over_at) WHERE handed_over_at IS NOT NULL;
        """
    )
