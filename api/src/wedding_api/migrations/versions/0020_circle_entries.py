"""Circle entries: Own Household and Households added to an Inviter's Circle (Spec 2.2, #131).

Revision ID: 0020
Revises: 0019

Additive only, so the previous API version still works (it never reads the new table).

- `circle_entries`: one row each time an Admin puts a Household in an Inviter's Circle (`added`) or
  marks it as the Inviter's Own Household (`own`): who and when, and, once ended, who and when.
  Ended, never deleted. A live entry (`removed_at` null) is one more way into the Circle in the one
  access check. At most one live Own Household per Inviter, and one live entry per Inviter and Household.
- `planning_history.event` gains `circle_added`, `circle_removed` and `own_household_marked`
  (Change Proposer uses the existing `proposer_changed`). Widening a CHECK, so old rows stay valid.
"""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE circle_entries (
            id uuid PRIMARY KEY,
            seq bigint GENERATED ALWAYS AS IDENTITY,
            inviter_id uuid NOT NULL REFERENCES users (id),
            household_id uuid NOT NULL REFERENCES households (id),
            kind text NOT NULL CHECK (kind IN ('own', 'added')),
            added_by uuid NOT NULL REFERENCES users (id),
            added_at timestamptz NOT NULL DEFAULT now(),
            removed_at timestamptz,
            removed_by uuid REFERENCES users (id),
            CHECK ((removed_at IS NULL) = (removed_by IS NULL))
        );
        CREATE UNIQUE INDEX circle_entries_one_own ON circle_entries (inviter_id) WHERE kind = 'own' AND removed_at IS NULL;
        CREATE UNIQUE INDEX circle_entries_one_live ON circle_entries (inviter_id, household_id) WHERE removed_at IS NULL;
        CREATE INDEX circle_entries_by_household ON circle_entries (household_id) WHERE removed_at IS NULL;

        ALTER TABLE planning_history DROP CONSTRAINT planning_history_event_check;
        ALTER TABLE planning_history ADD CONSTRAINT planning_history_event_check CHECK (event IN (
            'proposed', 'merged', 'split', 'joined', 'edited', 'accepted', 'rejected', 'withdrawn', 'proposer_changed',
            'circle_added', 'circle_removed', 'own_household_marked'
        ));
        """
    )
