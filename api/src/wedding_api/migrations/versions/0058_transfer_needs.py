"""Transfer Needs (Spec 4.3, #202).

Revision ID: 0058
Revises: 0057

Additive only (one new table), so the previous API version still works.

- `transfer_needs`: whether a Guest needs a local ride (`needed` or `not_needed`) for one Ceremony
  and kind (arrival, to the Ceremony, from it, departure). A `needed` one has the place as typed, its
  city and a time of day (`HH:MM`); a `not_needed` one has none. No row means not yet answered. With
  who gave it, like `stay_needs`. Spec 6.1 turns the typed place into a pinned Place.
"""

from alembic import op

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE transfer_needs (
            guest_id uuid NOT NULL REFERENCES guests (id),
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            kind text NOT NULL CHECK (kind IN ('arrival', 'to_ceremony', 'from_ceremony', 'departure')),
            need text NOT NULL CHECK (need IN ('needed', 'not_needed')),
            place text,
            city text,
            pickup_time text CHECK (pickup_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'),
            on_behalf boolean NOT NULL,
            at timestamptz NOT NULL,
            actor_kind text NOT NULL CHECK (actor_kind IN ('household_link', 'guest_link', 'staff')),
            link_id uuid REFERENCES magic_links (id),
            user_id uuid REFERENCES users (id),
            how text NOT NULL CHECK (how IN ('app', 'phone', 'in_person', 'family_list', 'message')),
            CONSTRAINT transfer_needs_details CHECK (
                (need = 'needed' AND place IS NOT NULL AND city IS NOT NULL AND pickup_time IS NOT NULL)
                OR (need = 'not_needed' AND place IS NULL AND city IS NULL AND pickup_time IS NULL)
            ),
            CONSTRAINT transfer_needs_one_actor CHECK (
                (actor_kind = 'staff' AND user_id IS NOT NULL AND link_id IS NULL)
                OR (actor_kind <> 'staff' AND link_id IS NOT NULL AND user_id IS NULL)
            ),
            PRIMARY KEY (guest_id, ceremony_id, kind)
        );
        """
    )
