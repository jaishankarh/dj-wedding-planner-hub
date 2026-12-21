"""Re-uploading a sheet and the Past imports list (Spec 2.3, #145).

Revision ID: 0024
Revises: 0023

Two nullable columns on `import_batches`, nothing else (an expand: the previous API version never
reads them).

- `file_name`: the name the file was uploaded under, trimmed to 120 characters, for the Past imports
  list. Never logged (ADR-021); the file itself is still never stored.
- `fingerprint`: a SHA-256 of what the preview depended on (the Households its row groups matched or
  nearly matched, their Guests and Contact links, the Household Size Cap). Apply recomputes it and
  refuses a preview whose fingerprint differs (`409 stale_preview`).
"""

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute("ALTER TABLE import_batches ADD COLUMN file_name text")
    op.execute("ALTER TABLE import_batches ADD COLUMN fingerprint text")
