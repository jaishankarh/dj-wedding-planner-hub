"""Magic Links (Spec 0.2, #155; ADR-024, ADR-030).

Revision ID: 0014
Revises: 0013

Additive only (one new table), so the previous API version still works. A row is one issued
Magic Link: its kind, its Household (and Guest, for a Guest Link), an HMAC of the token (never
the token), who issued it and when, and who revoked it and when. At most one live (unrevoked)
link per Household for Household Links and per Guest for Guest Links. Household and Guest ids
are plain UUIDs until Spec 2.1 creates those tables and adds the foreign keys in its own expand
migration.
"""

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE magic_links (
            id uuid PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('household', 'guest')),
            household_id uuid NOT NULL,
            guest_id uuid,
            token_hash text NOT NULL UNIQUE,
            issued_at timestamptz NOT NULL DEFAULT now(),
            issued_by uuid REFERENCES users (id),
            revoked_at timestamptz,
            revoked_by uuid REFERENCES users (id),
            CONSTRAINT magic_links_guest_only_on_guest_links CHECK ((kind = 'guest') = (guest_id IS NOT NULL)),
            CONSTRAINT magic_links_revoker_only_when_revoked CHECK (revoked_at IS NOT NULL OR revoked_by IS NULL)
        );
        -- One live link per Household (Household Links) and per Guest (Guest Links), whatever races.
        CREATE UNIQUE INDEX magic_links_one_live_household ON magic_links (household_id)
            WHERE kind = 'household' AND revoked_at IS NULL;
        CREATE UNIQUE INDEX magic_links_one_live_guest ON magic_links (guest_id)
            WHERE kind = 'guest' AND revoked_at IS NULL;
        """
    )
