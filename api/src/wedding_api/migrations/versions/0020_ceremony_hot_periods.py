"""One default Hot Period per Ceremony (Spec 4.5, #193).

Revision ID: 0020
Revises: 0019

Additive only (one partial unique index on the existing nullable `hot_periods.ceremony_id`), so the
previous API version still works: it never writes that column. A Ceremony's default Hot Period is the
row whose `ceremony_id` names it; hand-made ones keep `ceremony_id` null and are not limited.
"""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute("CREATE UNIQUE INDEX hot_periods_one_per_ceremony ON hot_periods (ceremony_id) WHERE ceremony_id IS NOT NULL")
