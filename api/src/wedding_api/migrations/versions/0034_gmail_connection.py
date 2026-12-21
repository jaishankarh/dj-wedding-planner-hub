"""Connect Gmail (Spec 4.5, #188): the one-time attempts, and when the refused-grant event last went out.

Revision ID: 0034
Revises: 0033

Additive only (a new table and one nullable column), so the previous API version still works: it never
reads either.

- `gmail_connect_attempts`: one row per Connect Gmail started and not yet finished. The `state` Google
  sends back is stored only as a hash and used once (the row is deleted when it is used); the PKCE
  `code_verifier` lives here until then (it is useless without the code Google issues, and short-lived);
  the address is the one the Super Admin said they are connecting. No token is ever stored here: the
  refresh token goes to one SSM parameter and nowhere else.
- `sending_account_settings.gmail_event_at`: when the `email send failed` event for a refused grant last
  went out, so it is raised at most once an hour.
"""

from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE gmail_connect_attempts (
            state_hash text PRIMARY KEY,
            code_verifier text NOT NULL,
            address text NOT NULL,
            started_by uuid NOT NULL REFERENCES users (id),
            started_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL
        );
        ALTER TABLE sending_account_settings ADD COLUMN gmail_event_at timestamptz;
        """
    )
