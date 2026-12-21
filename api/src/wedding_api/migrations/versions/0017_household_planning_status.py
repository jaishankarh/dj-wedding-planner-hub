"""Households gain a planning status and a Proposer (Spec 2.2, #126).

Revision ID: 0017
Revises: 0016

Additive only, so the previous API version (which inserts Households without these columns) still
works: `planning_status` defaults to `accepted`, which is what every Household made before Spec 2.2
is. Existing rows are backfilled as proposed and accepted by whoever created them (`created_by`), so
every Household has a Proposer from the start.

- `planning_status`: `proposed`, `accepted`, `rejected` or `withdrawn` (text with a check, so a later
  spec extends it with an expand migration). Every Household feature outside planning sees `accepted`
  only (the one staff access check, `access.py`).
- `proposer_id`: the User it is accepted under, whose Quota it counts against; set at Acceptance,
  changed only by Change Proposer (#131).
- `accepted_at`, `accepted_by`: when and by whom it was accepted.
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE households
            ADD COLUMN planning_status text NOT NULL DEFAULT 'accepted'
                CONSTRAINT households_planning_status CHECK (planning_status IN ('proposed', 'accepted', 'rejected', 'withdrawn')),
            ADD COLUMN proposer_id uuid REFERENCES users (id),
            ADD COLUMN accepted_at timestamptz,
            ADD COLUMN accepted_by uuid REFERENCES users (id);
        UPDATE households SET proposer_id = created_by, accepted_by = created_by, accepted_at = created_at
            WHERE planning_status = 'accepted' AND proposer_id IS NULL;
        CREATE INDEX households_accepted_proposer ON households (proposer_id) WHERE planning_status = 'accepted';
        """
    )
