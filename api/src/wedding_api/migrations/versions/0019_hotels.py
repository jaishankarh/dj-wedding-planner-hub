"""Hotels, Room Types and Room Blocks (Spec 6.1, #305).

Revision ID: 0019
Revises: 0017

Additive only (new tables), so the previous API version still works. (0018 belongs to a parallel ticket
of the same spec; the merge re-chains the revisions.)

- `hotels`: a Hotel is a Place (`place_id`, unique: one Hotel per Place) with *ID required at check-in*
  (what Spec 9.1 reads), check-in and check-out times and a note. The Vendor link arrives with the
  Vendors ticket (#306).
- `room_types`: name (once per Hotel, whatever its case), `sleeps` (>= 1), `max_occupancy` (>= sleeps),
  the usual price per night and the extra-bed price (INR, whole rupees, shown only with View Costs),
  `features` (a set of fixed codes) and `active`. Never deleted, only deactivated.
- `room_block_nights`: one row per Room Type and night: rooms held and the release date (not after
  the night). A Room Block is entered for a run of nights and stored per night.
- No Guest or Household data lives here, so no eraser (#213).
"""

from alembic import op

revision = "0019"
down_revision = "0017"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE hotels (
            id uuid PRIMARY KEY,
            place_id uuid NOT NULL UNIQUE REFERENCES places (id),
            id_required_at_check_in boolean NOT NULL DEFAULT false,
            check_in_time time,
            check_out_time time,
            note text CHECK (length(note) <= 1000),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE room_types (
            id uuid PRIMARY KEY,
            hotel_id uuid NOT NULL REFERENCES hotels (id),
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
            sleeps integer NOT NULL CHECK (sleeps >= 1),
            max_occupancy integer NOT NULL,
            usual_price_per_night integer CHECK (usual_price_per_night >= 0),
            extra_bed_price integer CHECK (extra_bed_price >= 0),
            features text[] NOT NULL DEFAULT '{}'
                CHECK (features <@ ARRAY['ground_floor_or_lift', 'accessible_bathroom', 'western_toilet', 'ac', 'extra_bed_allowed']),
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT room_types_max_at_least_sleeps CHECK (max_occupancy >= sleeps)
        );
        CREATE UNIQUE INDEX room_types_name_per_hotel ON room_types (hotel_id, lower(btrim(name)));
        CREATE TABLE room_block_nights (
            room_type_id uuid NOT NULL REFERENCES room_types (id),
            night date NOT NULL,
            rooms_held integer NOT NULL CHECK (rooms_held >= 0),
            release_date date NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (room_type_id, night),
            CONSTRAINT room_block_release_not_after_night CHECK (release_date <= night)
        );
        """
    )
