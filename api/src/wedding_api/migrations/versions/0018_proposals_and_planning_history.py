"""Proposals and the planning history (Spec 2.2, #127).

Revision ID: 0018
Revises: 0017

Additive only, so the previous API version still works.

- `proposals`: one row per proposer per Proposed Household: who, their note (at most 500), when,
  when they withdrew (null while live), and how it arrived (direct, merged, joined, bulk import).
  A Household's planning status is the Household's; `withdrawn_at` is the proposer's own.
- `planning_history`: append-only, one row per planning event (proposed, merged, split, joined,
  edited, accepted, rejected, withdrawn, proposer changed) with actor, the proposers concerned
  and the note. Never deleted. A Rejection's note lives here (what the proposers read).
- `household_contacts.added_by_proposer` and `guests.added_by_proposer`: which proposer added a
  Contact link or Guest on a Proposed Household (null: not added through a proposal). Merging
  and splitting (#129) and "only what you added" views use it.

Existing Households are backfilled with a direct proposal by their Proposer, with `proposed` and
`accepted` history, so every Household has a planning history from the start.
"""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE proposals (
            id uuid PRIMARY KEY,
            household_id uuid NOT NULL REFERENCES households (id),
            proposer_id uuid NOT NULL REFERENCES users (id),
            note text CHECK (length(note) <= 500),
            proposed_at timestamptz NOT NULL DEFAULT now(),
            withdrawn_at timestamptz,
            how text NOT NULL DEFAULT 'direct' CHECK (how IN ('direct', 'merged', 'joined', 'bulk_import'))
        );
        CREATE UNIQUE INDEX proposals_one_per_proposer ON proposals (household_id, proposer_id);
        CREATE INDEX proposals_by_proposer ON proposals (proposer_id);

        CREATE TABLE planning_history (
            id uuid PRIMARY KEY,
            seq bigint GENERATED ALWAYS AS IDENTITY,
            household_id uuid NOT NULL REFERENCES households (id),
            event text NOT NULL CHECK (event IN (
                'proposed', 'merged', 'split', 'joined', 'edited', 'accepted', 'rejected', 'withdrawn', 'proposer_changed'
            )),
            actor_id uuid REFERENCES users (id),
            proposers uuid[] NOT NULL DEFAULT '{}',
            note text,
            at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX planning_history_newest ON planning_history (household_id, seq DESC);

        ALTER TABLE household_contacts ADD COLUMN added_by_proposer uuid REFERENCES users (id);
        ALTER TABLE guests ADD COLUMN added_by_proposer uuid REFERENCES users (id);

        INSERT INTO proposals (id, household_id, proposer_id, proposed_at, how)
            SELECT gen_random_uuid(), id, proposer_id, created_at, 'direct' FROM households WHERE proposer_id IS NOT NULL;
        INSERT INTO planning_history (id, household_id, event, actor_id, proposers, at)
            SELECT gen_random_uuid(), id, 'proposed', proposer_id, ARRAY[proposer_id], created_at
            FROM households WHERE proposer_id IS NOT NULL;
        INSERT INTO planning_history (id, household_id, event, actor_id, proposers, at)
            SELECT gen_random_uuid(), id, 'accepted', accepted_by, ARRAY[proposer_id], accepted_at
            FROM households WHERE proposer_id IS NOT NULL;
        """
    )
