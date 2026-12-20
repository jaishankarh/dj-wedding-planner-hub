"""The Sending Account setting and the record of every email (Spec 4.5, #183, ADR-029).

Revision ID: 0017
Revises: 0016

Additive only (two new tables and two nullable columns), so the previous API version still works.

- `sending_account_settings`: one row, inserted here with its defaults so every environment
  (production included) has it without seeding: the chosen account (`wedding_domain` or `gmail`,
  default `wedding_domain`), the daily budget (1 to 2000, default 400; the Email Queue ticket applies
  it), and the Gmail connection (address, state `not_connected` / `connected` / `grant_refused`, when
  and by whom). The refresh token never lives here: it goes to SSM when Gmail can connect.
- `emails`: one row per email (`seq` orders rows written in the same instant) the app sends, whatever its Stream: stream, priority (`code` or
  `normal`), recipient, the Contact when there is one, the origin (what kind of message), the
  Sending Account that sent it, provider and provider message id, status, status history, error
  code and times. No body and no Magic Link token is ever stored. Kept until the Wind-down deletes
  everything (ADR-016).
- `settings_history` gains `old_text` and `new_text` so a setting that is a choice (the Sending
  Account) is kept as readable text next to the whole numbers the planning rules use.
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
        CREATE TABLE sending_account_settings (
            id smallint PRIMARY KEY CHECK (id = 1),
            chosen_account text NOT NULL DEFAULT 'wedding_domain' CHECK (chosen_account IN ('wedding_domain', 'gmail')),
            daily_budget integer NOT NULL DEFAULT 400 CHECK (daily_budget BETWEEN 1 AND 2000),
            gmail_address text,
            gmail_state text NOT NULL DEFAULT 'not_connected' CHECK (gmail_state IN ('not_connected', 'connected', 'grant_refused')),
            gmail_connected_at timestamptz,
            gmail_connected_by uuid REFERENCES users (id),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES users (id)
        );
        INSERT INTO sending_account_settings (id) VALUES (1);

        CREATE TABLE emails (
            seq bigint GENERATED ALWAYS AS IDENTITY,
            id uuid PRIMARY KEY,
            stream text NOT NULL CHECK (stream IN ('invites', 'rsvp', 'codes', 'updates')),
            priority text NOT NULL CHECK (priority IN ('code', 'normal')),
            recipient text NOT NULL,
            contact_id uuid REFERENCES contacts (id),
            origin text NOT NULL,
            sending_account text NOT NULL CHECK (sending_account IN ('wedding_domain', 'gmail')),
            provider text,
            provider_message_id text,
            status text NOT NULL CHECK (status IN
                ('queued', 'handed_over', 'delivered', 'bounced', 'complained', 'failed', 'cancelled')),
            status_history jsonb NOT NULL DEFAULT '[]'::jsonb,
            error_code text,
            queued_at timestamptz NOT NULL DEFAULT now(),
            handed_over_at timestamptz
        );
        CREATE INDEX emails_newest ON emails (seq DESC);
        CREATE INDEX emails_by_provider_message ON emails (provider_message_id) WHERE provider_message_id IS NOT NULL;

        ALTER TABLE settings_history ADD COLUMN old_text text, ADD COLUMN new_text text;
        """
    )
