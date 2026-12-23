"""Attendance, the first RSVP answers (Spec 4.3, #196).

Revision ID: 0043
Revises: 0042

Additive only (a new table and a new nullable column), so the previous API version still works.

- `attendance`: a Guest's answer for one Ceremony, `attending` or `not_attending`; no row means not
  yet answered. With who last changed it (`actor_kind`, and the Magic Link or User), `how`, whether
  it was entered on the Household's behalf, and when.
- `household_history.link_id`: the Magic Link that made a change, where no User did.
"""

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE attendance (
            guest_id uuid NOT NULL REFERENCES guests (id),
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            answer text NOT NULL CHECK (answer IN ('attending', 'not_attending')),
            actor_kind text NOT NULL CHECK (actor_kind IN ('household_link', 'guest_link', 'staff')),
            link_id uuid REFERENCES magic_links (id),
            user_id uuid REFERENCES users (id),
            how text NOT NULL CHECK (how IN ('app', 'phone', 'in_person', 'family_list')),
            on_behalf boolean NOT NULL,
            at timestamptz NOT NULL,
            PRIMARY KEY (guest_id, ceremony_id),
            CONSTRAINT attendance_one_actor CHECK (
                (actor_kind = 'staff' AND user_id IS NOT NULL AND link_id IS NULL)
                OR (actor_kind <> 'staff' AND link_id IS NOT NULL AND user_id IS NULL)
            )
        );
        CREATE INDEX attendance_ceremony ON attendance (ceremony_id);
        ALTER TABLE household_history ADD COLUMN link_id uuid REFERENCES magic_links (id);
        """
    )
