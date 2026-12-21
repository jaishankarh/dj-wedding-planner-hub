"""Hot Periods (Spec 4.5, #185).

Revision ID: 0031
Revises: 0030

Additive only (one new table), so the previous API version still works. A Hot Period is a stretch
of time (an instant to an instant, shown in India time) during which a warm ping every 5 minutes
keeps one API instance ready. Each row is reconciled with one EventBridge Scheduler schedule:

- `schedule_name`: the schedule's name (`hot-period-<id>`), so a retry or delete finds it;
- `schedule_state`: `in_place` (the schedule exists and matches the row), `not_in_place` (the last
  scheduler call failed; Retry reconciles again) or `deleted` (no schedule: switched off or ended);
- `ceremony_id`: set for a Ceremony's default Hot Period (#193); null for one an Admin added.

Rows are kept until the Wind-down deletes everything (Spec 4.5, assumption 15).
"""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE hot_periods (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
            starts_at timestamptz NOT NULL,
            ends_at timestamptz NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            ceremony_id uuid REFERENCES ceremonies (id),
            schedule_name text NOT NULL,
            schedule_state text NOT NULL DEFAULT 'not_in_place'
                CHECK (schedule_state IN ('in_place', 'not_in_place', 'deleted')),
            created_by uuid NOT NULL REFERENCES users (id),
            updated_by uuid NOT NULL REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CHECK (ends_at > starts_at)
        );
        CREATE UNIQUE INDEX hot_periods_schedule_name ON hot_periods (schedule_name);
        CREATE INDEX hot_periods_by_start ON hot_periods (starts_at);
        """
    )
