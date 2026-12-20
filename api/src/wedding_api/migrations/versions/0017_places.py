"""Places (Spec 6.1, #303).

Revision ID: 0017
Revises: 0016

One additive migration (a new table only), so the previous API version still works.

- `places`: the wedding's real places. Name, address (optional), city (text, compared
  case-insensitively with Ceremony cities), kind, the pin (`lat`, `lng`: both or neither) with its
  `pin_source` (`google` or `hand`, set exactly when pinned), the Google place ID (one Place per ID),
  when a Google pin was fetched (`pin_fetched_at`, the 25-day refresh of #311), why a Place has no
  pin (`unpinned_reason`: `never_pinned` or `refresh_failed`, set exactly when unpinned), `scope`
  (`shared`, or `household` with its Household: never offered to anyone else, arrives with #309),
  who created it and `merged_into` (a merged duplicate is kept, pointing at the Place it became).
- Nothing in this table is Guest or Household data while only `shared` Places exist; the
  `household` scope registers its eraser with #213 in #309.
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
        CREATE TABLE places (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
            address text CHECK (length(address) <= 500),
            city text NOT NULL CHECK (length(btrim(city)) BETWEEN 1 AND 100),
            kind text NOT NULL DEFAULT 'other' CHECK (kind IN ('station', 'airport', 'hotel', 'venue', 'home', 'other')),
            lat numeric(8, 6) CHECK (lat BETWEEN -90 AND 90),
            lng numeric(9, 6) CHECK (lng BETWEEN -180 AND 180),
            pin_source text CHECK (pin_source IN ('google', 'hand')),
            google_place_id text CHECK (length(google_place_id) <= 300),
            pin_fetched_at timestamptz,
            unpinned_reason text CHECK (unpinned_reason IN ('never_pinned', 'refresh_failed')),
            scope text NOT NULL DEFAULT 'shared' CHECK (scope IN ('shared', 'household')),
            household_id uuid REFERENCES households (id),
            merged_into uuid REFERENCES places (id),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT places_pin_whole CHECK ((lat IS NULL) = (lng IS NULL)),
            CONSTRAINT places_pin_source_with_pin CHECK ((lat IS NULL) = (pin_source IS NULL)),
            CONSTRAINT places_unpinned_reason_without_pin CHECK ((lat IS NULL) = (unpinned_reason IS NOT NULL)),
            CONSTRAINT places_scope_household CHECK ((scope = 'household') = (household_id IS NOT NULL)),
            CONSTRAINT places_not_merged_into_itself CHECK (merged_into IS NULL OR merged_into <> id)
        );
        CREATE UNIQUE INDEX places_google_place_id ON places (google_place_id) WHERE google_place_id IS NOT NULL;
        CREATE INDEX places_city ON places (lower(city));
        CREATE INDEX places_household ON places (household_id) WHERE household_id IS NOT NULL;
        """
    )
