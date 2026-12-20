"""Super Admin Override: live overrides and their history (Spec 1.2, #133).

Revision ID: 0007
Revises: 0006

Additive only (new tables), so the previous API version still works: it ignores these tables, and
View ID Proofs grants it writes simply have no override. `overrides` holds one row per override,
never deleted; a lift fills `lifted_at`. A partial unique index allows one live override per kind
and target. `override_history` is append-only (overridden, changed, lifted).
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE overrides (
            id uuid PRIMARY KEY,
            kind text NOT NULL,
            target text NOT NULL,
            value jsonb NOT NULL,
            previous_value jsonb,
            reason text,
            set_by uuid NOT NULL REFERENCES users (id),
            set_at timestamptz NOT NULL DEFAULT now(),
            changed_at timestamptz,
            lifted_at timestamptz,
            lifted_by uuid REFERENCES users (id),
            lift_note text
        );
        CREATE UNIQUE INDEX overrides_one_live ON overrides (kind, target) WHERE lifted_at IS NULL;

        CREATE TABLE override_history (
            id bigserial PRIMARY KEY,
            override_id uuid NOT NULL REFERENCES overrides (id),
            kind text NOT NULL,
            target text NOT NULL,
            event text NOT NULL CHECK (event IN ('overridden', 'changed', 'lifted')),
            old_value jsonb,
            new_value jsonb,
            note text,
            by_id uuid NOT NULL REFERENCES users (id),
            at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX override_history_newest ON override_history (at DESC, id DESC);
        """
    )
