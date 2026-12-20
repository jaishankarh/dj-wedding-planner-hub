"""Import Batches and their preview rows (Spec 2.3, #142).

Revision ID: 0017
Revises: 0016

Two new tables, nothing changed in existing ones (an expand, so the previous API version still works).

- `import_batches`: the record that stays: uploader, file kind (never the file name or any cell),
  status (`previewed`, `applied`, `cancelled`, `expired`), counts, when created, expires and applied.
- `import_batch_rows`: the parsed preview, one row per planned Household (`payload` holds its Guests,
  Contacts, row numbers and errors). Present only while the batch is `previewed`; applying,
  cancelling or expiry (24 hours) deletes them. The uploaded file itself is never stored anywhere.
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE import_batches (
            id uuid PRIMARY KEY,
            uploaded_by uuid NOT NULL REFERENCES users (id),
            file_kind text NOT NULL CHECK (file_kind IN ('csv', 'xlsx')),
            status text NOT NULL CHECK (status IN ('previewed', 'applied', 'cancelled', 'expired')),
            summary jsonb NOT NULL,
            created_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            applied_at timestamptz
        )
        """
    )
    op.execute("CREATE INDEX import_batches_uploader ON import_batches (uploaded_by, created_at DESC)")
    op.execute(
        """
        CREATE TABLE import_batch_rows (
            batch_id uuid NOT NULL REFERENCES import_batches (id),
            seq integer NOT NULL,
            action text NOT NULL CHECK (action IN ('create', 'update', 'skip', 'error')),
            payload jsonb NOT NULL,
            PRIMARY KEY (batch_id, seq)
        )
        """
    )
