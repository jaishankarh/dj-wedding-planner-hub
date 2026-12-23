"""More than one token for a Magic Link sent by Bulk email (Spec 4.5, #191).

Revision ID: 0047
Revises: 0046

Expand only, so the previous API version still works: a new table and a nullable column, which it
neither reads nor writes. It opens a link by the token in `magic_links.token_hash` alone.

- `magic_links.issued_for`: the send a link was made for (`bulk-run:<id>`); null otherwise.
- `magic_link_tokens`: further tokens of one link, one for each further email rendered with it.
  Only their hashes, as `magic_links.token_hash` (ADR-024). They open what the link opens and stop
  when it is revoked: the link row alone says whether it is live.
"""

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE magic_links ADD COLUMN issued_for text;

        CREATE TABLE magic_link_tokens (
            token_hash text PRIMARY KEY,
            link_id uuid NOT NULL REFERENCES magic_links (id),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX magic_link_tokens_link ON magic_link_tokens (link_id);
        """
    )
