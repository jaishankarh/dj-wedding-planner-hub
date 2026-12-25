"""Travel Need per Travel Leg (Spec 4.3, #201).

Revision ID: 0051
Revises: 0050

Additive only (one new table), so the previous API version still works.

- `travel_needs`: a Guest's `host_arranged`, `self_arranged` or `not_needed` for one leg. Legs are
  derived, never stored, so a row names its leg: the direction and the two places, matched by
  `from_key` and `to_key` (casefolded) and kept as shown in `from_place` and `to_place`. A row whose
  leg is no longer derived stays; no row means not yet answered. With who gave it, like `stay_needs`.
"""

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE travel_needs (
            guest_id uuid NOT NULL REFERENCES guests (id),
            direction text NOT NULL CHECK (direction IN ('outbound', 'between', 'return')),
            from_key text NOT NULL,
            to_key text NOT NULL,
            from_place text NOT NULL,
            to_place text NOT NULL,
            need text NOT NULL CHECK (need IN ('host_arranged', 'self_arranged', 'not_needed')),
            on_behalf boolean NOT NULL,
            at timestamptz NOT NULL,
            actor_kind text NOT NULL CHECK (actor_kind IN ('household_link', 'guest_link', 'staff')),
            link_id uuid REFERENCES magic_links (id),
            user_id uuid REFERENCES users (id),
            how text NOT NULL CHECK (how IN ('app', 'phone', 'in_person', 'family_list', 'message')),
            CONSTRAINT travel_needs_one_actor CHECK (
                (actor_kind = 'staff' AND user_id IS NOT NULL AND link_id IS NULL)
                OR (actor_kind <> 'staff' AND link_id IS NOT NULL AND user_id IS NULL)
            ),
            PRIMARY KEY (guest_id, direction, from_key, to_key)
        );
        """
    )
