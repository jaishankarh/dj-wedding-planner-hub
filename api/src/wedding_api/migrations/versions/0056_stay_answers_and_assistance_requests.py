"""Stay Window, Stay Need and Assistance Requests (Spec 4.3, #200).

Revision ID: 0056
Revises: 0055

Additive only (three new tables), so the previous API version still works.

- `stay_windows`: a Guest's arrival and departure dates (equal for "same day"); no row means not yet
  answered.
- `stay_needs`: `host_arranged`, `self_arranged` or `not_needed`; no row means not yet answered.
- Both with who gave the answer, like `attendance`.
- `assistance_requests` (ADR-022): kind `stay`, `leg` or `transfer` (the last two from #201, #202),
  the Guest, the source answer within the kind, the state, who asked and how, and when. At most one
  `requested` record per Guest, kind and source. Spec 6.2 adds the Approved and Declined states.
"""

from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None

phase = "expand"

_ACTOR = """
            actor_kind text NOT NULL CHECK (actor_kind IN ('household_link', 'guest_link', 'staff')),
            link_id uuid REFERENCES magic_links (id),
            user_id uuid REFERENCES users (id),
            how text NOT NULL CHECK (how IN ('app', 'phone', 'in_person', 'family_list', 'message')),
            CONSTRAINT {table}_one_actor CHECK (
                (actor_kind = 'staff' AND user_id IS NOT NULL AND link_id IS NULL)
                OR (actor_kind <> 'staff' AND link_id IS NOT NULL AND user_id IS NULL)
            )
"""


def upgrade(app_env: str) -> None:
    op.execute(
        f"""
        CREATE TABLE stay_windows (
            guest_id uuid PRIMARY KEY REFERENCES guests (id),
            arrival_date date NOT NULL,
            departure_date date NOT NULL CHECK (departure_date >= arrival_date),
            on_behalf boolean NOT NULL,
            at timestamptz NOT NULL,
            {_ACTOR.format(table="stay_windows")}
        );
        CREATE TABLE stay_needs (
            guest_id uuid PRIMARY KEY REFERENCES guests (id),
            need text NOT NULL CHECK (need IN ('host_arranged', 'self_arranged', 'not_needed')),
            on_behalf boolean NOT NULL,
            at timestamptz NOT NULL,
            {_ACTOR.format(table="stay_needs")}
        );
        CREATE TABLE assistance_requests (
            id uuid PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('leg', 'stay', 'transfer')),
            guest_id uuid NOT NULL REFERENCES guests (id),
            source text NOT NULL,
            state text NOT NULL CHECK (state IN ('requested', 'withdrawn')),
            requested_at timestamptz NOT NULL,
            updated_at timestamptz NOT NULL,
            {_ACTOR.format(table="assistance_requests")}
        );
        CREATE UNIQUE INDEX assistance_requests_one_open ON assistance_requests (guest_id, kind, source)
            WHERE state = 'requested';
        CREATE INDEX assistance_requests_guest ON assistance_requests (guest_id, kind);
        """
    )
