"""Excel files, the mapping step and remembered mappings (Spec 2.3, #144).

Revision ID: 0021
Revises: 0020

Only additions and a widened check, so the previous API version still works (an expand).

- `import_batches.status` also allows `uploaded`: the file is read and waiting for a sheet and a mapping.
  New columns `sheet_name` and `mapping` (field -> heading) record what the preview used.
- `import_batch_sheets`: the uploaded sheets as plain strings (headings, rows, sheet row numbers),
  kept only while the batch is `uploaded` or `previewed` so the mapping can be chosen or changed.
  Deleted on apply, cancel and expiry, like `import_batch_rows`. The file itself is never stored.
- `import_mappings`: the uploader's last mapping per exact set of headings (`headings_key` is a
  SHA-256 of the sorted headings; `mapping` is field -> heading text, never a cell value).
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute("ALTER TABLE import_batches DROP CONSTRAINT import_batches_status_check")
    op.execute(
        "ALTER TABLE import_batches ADD CONSTRAINT import_batches_status_check"
        " CHECK (status IN ('uploaded', 'previewed', 'applied', 'cancelled', 'expired'))"
    )
    op.execute("ALTER TABLE import_batches ADD COLUMN sheet_name text")
    op.execute("ALTER TABLE import_batches ADD COLUMN mapping jsonb")
    op.execute(
        """
        CREATE TABLE import_batch_sheets (
            batch_id uuid NOT NULL REFERENCES import_batches (id),
            seq integer NOT NULL,
            name text NOT NULL,
            hidden boolean NOT NULL,
            problem text,
            headings jsonb NOT NULL,
            row_numbers jsonb NOT NULL,
            cells jsonb NOT NULL,
            PRIMARY KEY (batch_id, seq)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE import_mappings (
            uploaded_by uuid NOT NULL REFERENCES users (id),
            headings_key text NOT NULL,
            mapping jsonb NOT NULL,
            updated_at timestamptz NOT NULL,
            PRIMARY KEY (uploaded_by, headings_key)
        )
        """
    )
