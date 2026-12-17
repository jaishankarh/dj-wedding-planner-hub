"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Created: ${create_date}
"""

from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = None
depends_on = None

# Forward-only (ADR-020). Set the phase: "expand" (safe for the previous Release)
# or "contract" (removes something the previous Release used). No downgrade().
phase = "expand"


def upgrade(app_env: str) -> None:
    ${upgrades if upgrades else "pass"}
