"""Schedule Changes (Spec 3.1, #184).

Revision ID: 0012
Revises: 0011

Additive only (a new table), so the previous API version still works. A Schedule Change records the
Ceremony's schedule it was proposed against (`against_*`), the proposed fields (`changes`, a JSON
object whose keys are the changed fields among date, start_time, venue and city, each a new value or
null to clear; a field not named is unchanged), and its status. At most one Proposed per Ceremony
(partial unique index). Rows are never deleted: the Confirmed ones are the Ceremony's schedule history.
Status is text with a check constraint so a later expand migration can extend it.
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE schedule_changes (
            id uuid PRIMARY KEY,
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            proposed_by uuid NOT NULL REFERENCES users (id),
            proposed_at timestamptz NOT NULL,
            reason text CHECK (reason IS NULL OR char_length(reason) BETWEEN 1 AND 300),
            against_date date,
            against_start_time time,
            against_venue text,
            against_city text NOT NULL,
            changes jsonb NOT NULL CHECK (jsonb_typeof(changes) = 'object' AND changes <> '{}'::jsonb),
            status text NOT NULL DEFAULT 'proposed'
                CHECK (status IN ('proposed', 'confirmed', 'declined', 'withdrawn', 'superseded')),
            decided_by uuid REFERENCES users (id),
            decided_at timestamptz,
            decision_note text CHECK (decision_note IS NULL OR char_length(decision_note) BETWEEN 1 AND 300),
            reach_seen integer CHECK (reach_seen IS NULL OR reach_seen >= 0),
            CHECK ((status = 'proposed') = (decided_at IS NULL))
        );
        CREATE UNIQUE INDEX schedule_changes_one_proposed ON schedule_changes (ceremony_id) WHERE status = 'proposed';
        CREATE INDEX schedule_changes_by_ceremony ON schedule_changes (ceremony_id, status);
        """
    )
