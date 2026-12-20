"""Households, Contacts and Guests, and the Household history (Spec 2.1, #134).

Revision ID: 0010
Revises: 0009

The whole of Spec 2.1's data model in one additive migration (new tables only), so the previous
API version still works and the spec's later tickets (#136 Contacts, #138 Guest details) need no
migration of their own. Spec 2.2's #126 adds planning status and Proposer to `households`.

Enumerations are text with check constraints, so a later spec extends them with an expand
migration (drop and re-add the constraint with more values). Nothing here is ever deleted by the
app: removal is a mark (`removed_at`, `removed_by`), and only Closing (Spec 9.2) deletes.

- `households`: name, default Side (seeds new Guests only), Preferred Language and Channel,
  home city, the optional Home location (`home_lat`, `home_lng`: both or neither), who created
  it, soft removal.
- `contacts`: one row per phone or email value wedding-wide (unique by normalised value);
  postal addresses are not de-duplicated. A postal address has a country (ISO 3166-1 alpha-2)
  and a postal code: a 6-digit PIN in India, optional and free-form (up to 12) elsewhere. A
  Contact's value never changes.
- `household_contacts`: which Households a Contact is linked to, and the adult Guest who owns
  it (null: the Household's). Unlinking sets `removed_at`; one live link per pair.
- `guests`: name, Side, Diet (null = not answered), Food and Access Needs (sets), birth date or
  stated age (at most one), Staff Note (≤ 200), origin, who added them, who last entered the
  details and how, soft removal. Health Notes live elsewhere (Spec 2.4, ADR-023).
- `household_history`: append-only; one row per change with actor, how, action and the changed
  fields' old and new values. `seq` orders rows written in the same instant.
"""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE households (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
            default_side text NOT NULL CHECK (default_side IN ('bride', 'groom')),
            preferred_language text NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'kn', 'ta', 'hi')),
            preferred_channel text CHECK (
                preferred_channel IN ('email', 'whatsapp', 'signal', 'telegram', 'hand_delivery', 'post')
            ),
            home_city text CHECK (length(home_city) <= 100),
            home_lat numeric(8, 6) CHECK (home_lat BETWEEN -90 AND 90),
            home_lng numeric(9, 6) CHECK (home_lng BETWEEN -180 AND 180),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            removed_at timestamptz,
            removed_by uuid REFERENCES users (id),
            CONSTRAINT households_home_location_whole CHECK ((home_lat IS NULL) = (home_lng IS NULL))
        );
        CREATE INDEX households_live_name ON households (lower(name)) WHERE removed_at IS NULL;

        CREATE TABLE contacts (
            id uuid PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('phone', 'email', 'postal')),
            value text,
            apps text[] NOT NULL DEFAULT '{}' CHECK (apps <@ ARRAY['whatsapp', 'signal', 'telegram']::text[]),
            address_lines text,
            city text,
            postal_code text CHECK (postal_code ~ '^[A-Z0-9][A-Z0-9 -]{0,11}$'),
            country text CHECK (country ~ '^[A-Z]{2}$'),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK ((kind = 'postal') = (value IS NULL)),
            CHECK (kind = 'postal' OR (address_lines IS NULL AND city IS NULL AND postal_code IS NULL AND country IS NULL)),
            CHECK (kind <> 'postal' OR country IS NOT NULL),
            CONSTRAINT contacts_india_pin CHECK (
                country IS DISTINCT FROM 'IN' OR (postal_code IS NOT NULL AND postal_code ~ '^[1-9][0-9]{5}$')
            ),
            CHECK (kind = 'phone' OR apps = '{}')
        );
        CREATE UNIQUE INDEX contacts_one_per_value ON contacts (kind, value) WHERE kind IN ('phone', 'email');

        CREATE TABLE guests (
            id uuid PRIMARY KEY,
            household_id uuid NOT NULL REFERENCES households (id),
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
            side text NOT NULL CHECK (side IN ('bride', 'groom')),
            diet text CHECK (diet IN ('veg', 'non_veg', 'jain')),
            food_needs text[] NOT NULL DEFAULT '{}'
                CHECK (food_needs <@ ARRAY['no_sugar', 'low_salt', 'satvik', 'vegan']::text[]),
            access_needs text[] NOT NULL DEFAULT '{}'
                CHECK (access_needs <@ ARRAY['wheelchair', 'no_stairs', 'walking_help']::text[]),
            birth_date date,
            stated_age smallint CHECK (stated_age BETWEEN 0 AND 120),
            staff_note text CHECK (length(staff_note) <= 200),
            origin text NOT NULL DEFAULT 'staff' CHECK (origin IN ('staff', 'household')),
            added_by uuid REFERENCES users (id),
            details_entered_by uuid REFERENCES users (id),
            details_entered_how text CHECK (details_entered_how IN ('app', 'phone', 'in_person', 'family_list')),
            details_entered_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            removed_at timestamptz,
            removed_by uuid REFERENCES users (id),
            CONSTRAINT guests_age_or_birth_date CHECK (birth_date IS NULL OR stated_age IS NULL)
        );
        CREATE INDEX guests_household ON guests (household_id) WHERE removed_at IS NULL;

        CREATE TABLE household_contacts (
            id uuid PRIMARY KEY,
            household_id uuid NOT NULL REFERENCES households (id),
            contact_id uuid NOT NULL REFERENCES contacts (id),
            owner_guest_id uuid REFERENCES guests (id),
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            removed_at timestamptz,
            removed_by uuid REFERENCES users (id)
        );
        CREATE UNIQUE INDEX household_contacts_one_live ON household_contacts (household_id, contact_id) WHERE removed_at IS NULL;
        CREATE INDEX household_contacts_contact ON household_contacts (contact_id) WHERE removed_at IS NULL;

        CREATE TABLE household_history (
            id uuid PRIMARY KEY,
            seq bigint GENERATED ALWAYS AS IDENTITY,
            household_id uuid NOT NULL REFERENCES households (id),
            guest_id uuid REFERENCES guests (id),
            contact_id uuid REFERENCES contacts (id),
            actor_id uuid REFERENCES users (id),
            how text NOT NULL CHECK (how IN ('app', 'phone', 'in_person', 'family_list')),
            action text NOT NULL,
            changes jsonb NOT NULL DEFAULT '{}',
            at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX household_history_newest ON household_history (household_id, seq DESC);
        """
    )
