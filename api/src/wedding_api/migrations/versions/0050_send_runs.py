"""Send Runs (Spec 4.4, #217).

Revision ID: 0050
Revises: 0049

Additive only (one new table), so the previous API version still works.

- `send_runs`: a sender's walk, one item at a time, through a snapshot of items (Households for the
  `invitation` source; Spec 5.4 adds its own source). Ids and codes only. One open run per sender.

`invitation_dispatches.send_run_id` (migration 0044) names the run a send was made in.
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
        CREATE TABLE send_runs (
            id uuid PRIMARY KEY,
            owner_id uuid NOT NULL REFERENCES users (id),
            source text NOT NULL DEFAULT 'invitation' CHECK (source ~ '^[a-z_]{1,30}$'),
            filter jsonb NOT NULL,
            items uuid[] NOT NULL,
            skipped uuid[] NOT NULL DEFAULT '{}',
            position integer NOT NULL DEFAULT 0 CHECK (position >= 0),
            started_at timestamptz NOT NULL,
            paused_at timestamptz,
            finished_at timestamptz
        );
        CREATE UNIQUE INDEX send_runs_one_open ON send_runs (owner_id) WHERE finished_at IS NULL;
        """
    )
