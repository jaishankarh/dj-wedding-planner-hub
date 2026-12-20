"""Age Group bands in the planning settings (Spec 1.2, #135).

Revision ID: 0008
Revises: 0007

Additive only (new columns with defaults), so the previous API version still works: it never reads
them. Child from 5, Teen from 13, Adult from 18 (the glossary's defaults); below Child from is
Infant. A `CHECK` backs the service's rule 1 <= Child from < Teen from < Adult from <= 25.
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE planning_settings
            ADD COLUMN child_from integer NOT NULL DEFAULT 5,
            ADD COLUMN teen_from integer NOT NULL DEFAULT 13,
            ADD COLUMN adult_from integer NOT NULL DEFAULT 18,
            ADD CONSTRAINT planning_settings_bands CHECK (1 <= child_from AND child_from < teen_from AND teen_from < adult_from AND adult_from <= 25);
        """
    )
