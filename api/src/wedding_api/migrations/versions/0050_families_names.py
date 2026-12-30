"""The families' names in the Privacy Notice (Spec 4.1, #208).

Revision ID: 0050
Revises: 0049

Additive only (one nullable column), so the previous API version still works. `planning_settings`
(the one row of Super Admin settings) gains `families_names`: how the families are named in the
Privacy Notice, or NULL until the Super Admin names them. Changes go into `settings_history` as
text (`families_names`).
"""

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        "ALTER TABLE planning_settings ADD COLUMN families_names text"
        " CHECK (char_length(families_names) BETWEEN 1 AND 120)"
    )
