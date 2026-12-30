"""Who took a Consent back on a link (Spec 4.1, #210; ADR-024).

Revision ID: 0054
Revises: 0053

Expand only:

- `consents.withdrawn_by_guest_id`: the adult who withdrew on their Guest Link. Null on a Household
  Link (no person is known), for staff and for earlier withdrawals. The previous API version ignores it.
"""

from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute("ALTER TABLE consents ADD COLUMN withdrawn_by_guest_id uuid REFERENCES guests (id);")
