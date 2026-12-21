"""Import Batches keep only the mapped columns (Spec 2.3, review fixes).

Revision ID: 0023
Revises: 0022

Only additions (an expand: the previous API version never reads them).

- `import_batches.file_sha256`: a SHA-256 of the uploaded bytes. The mapping step sends the file again;
  a different file is refused. The file itself is still never stored.
- `import_batches.mapped`: `{"numbers": [sheet row numbers], "rows": [{field: cell}]}`, only the columns
  the mapping used, so a preview can be run again without the file. Cleared on apply, cancel and expiry.
- `import_batch_sheets.cells` is no longer written (it holds `[]`): an unmapped column is dropped and
  never stored (ADR-023). Batches made before this change are scrubbed here.
"""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute("ALTER TABLE import_batches ADD COLUMN file_sha256 text")
    op.execute("ALTER TABLE import_batches ADD COLUMN mapped jsonb")
    op.execute("UPDATE import_batch_sheets SET cells = CAST('[]' AS jsonb)")
