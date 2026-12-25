"""Which Ceremonies each Vendor serves, and an Item's Vendor (Spec 6c.1, #325).

Revision ID: 0053
Revises: 0052

Expand only (one new table and one nullable column), so the previous API version still works. The
composite foreign key keeps an Item's Vendor to one serving its Ceremony (a null on either side is not
checked). Vendor and Ceremony ids only, no Guest or Household data, so no eraser (#213).
"""

from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE vendor_ceremonies (
            vendor_id uuid NOT NULL REFERENCES vendors (id),
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            added_by uuid NOT NULL REFERENCES users (id),
            added_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (vendor_id, ceremony_id)
        );
        CREATE INDEX vendor_ceremonies_ceremony ON vendor_ceremonies (ceremony_id);
        ALTER TABLE headcount_items ADD COLUMN vendor_id uuid;
        ALTER TABLE headcount_items ADD CONSTRAINT headcount_items_vendor_serves
            FOREIGN KEY (vendor_id, ceremony_id) REFERENCES vendor_ceremonies (vendor_id, ceremony_id);
        """
    )
