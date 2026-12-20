"""Vendors and Vehicle Types (Spec 6.1, #306).

Revision ID: 0018
Revises: 0020 (chained after the venue-Place migration; the merger may re-chain)

One additive migration (two new tables only), so the previous API version still works.

- `vendors`: the businesses the families hire (caterer, event organizer, decorator, hotel, cab agency,
  other) with the cities they serve (`cities`, or `all_cities`), business contact phone and email, a note
  and `active`. Never deleted: later records (Hotels, Expenses) point at them.
- `vehicle_types`: the kinds of cab (name, `seats` >= 1, usual price per trip in whole INR, optional,
  View Costs only), `step_free`, `wheelchair_ready` (implies step-free) and the cities they serve.
- Neither table holds Guest or Household data, so neither registers an eraser with #213.
"""

from alembic import op

revision = "0018"
down_revision = "0020"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE vendors (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
            kind text NOT NULL CHECK (kind IN ('caterer', 'event_organizer', 'decorator', 'hotel', 'cab_agency', 'other')),
            cities text[] NOT NULL DEFAULT '{}',
            all_cities boolean NOT NULL DEFAULT false,
            contact_phone text CHECK (length(contact_phone) <= 40),
            contact_email text CHECK (length(contact_email) <= 200),
            note text CHECK (length(note) <= 1000),
            active boolean NOT NULL DEFAULT true,
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT vendors_all_cities_names_none CHECK (NOT all_cities OR cardinality(cities) = 0)
        );
        CREATE INDEX vendors_kind ON vendors (kind);

        CREATE TABLE vehicle_types (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
            seats integer NOT NULL CHECK (seats >= 1),
            usual_price_per_trip integer CHECK (usual_price_per_trip >= 0),
            step_free boolean NOT NULL DEFAULT false,
            wheelchair_ready boolean NOT NULL DEFAULT false,
            cities text[] NOT NULL DEFAULT '{}',
            all_cities boolean NOT NULL DEFAULT false,
            active boolean NOT NULL DEFAULT true,
            created_by uuid REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT vehicle_types_wheelchair_needs_step_free CHECK (NOT wheelchair_ready OR step_free),
            CONSTRAINT vehicle_types_all_cities_names_none CHECK (NOT all_cities OR cardinality(cities) = 0)
        );
        """
    )
