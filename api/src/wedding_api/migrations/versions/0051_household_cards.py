"""Each Ceremony's card separately, remembered on the Household (Spec 4.4, #216).

Revision ID: 0051
Revises: 0050

Expand only, so the previous API version still works: a new column with a default. No asset
choice is stored: the Hero Asset and each Ceremony's card are its Shared-by-default asset (Spec 3.2).
"""

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute("ALTER TABLE households ADD COLUMN send_each_ceremony_asset boolean NOT NULL DEFAULT false")
