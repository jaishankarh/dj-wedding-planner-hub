"""The Dispatch log (Spec 4.4, #214).

Revision ID: 0044
Revises: 0043

Additive only (four new tables), so the previous API version still works.

- `invitation_dispatches`: one sending of an accepted Household's Invitation. All six Channels, both
  modes and the Bulk fields (Spec 4.5 writes them). Never the message text, the Household Link or
  its token, or a Contact's value: only the Contact's id.
- `dispatch_ceremonies`, `dispatch_assets`: the Ceremonies and Ceremony Assets the message carried.
- `dispatch_status_events`: append-only; `provider_event_id` unique, so an event is taken once.

Erasure (#213) must register an eraser for these tables.
"""

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None

phase = "expand"

_STATUSES = "('opened', 'not_sent', 'queued', 'handed_over', 'delivered', 'bounced', 'complained', 'failed')"


def upgrade(app_env: str) -> None:
    op.execute(
        f"""
        CREATE TABLE invitation_dispatches (
            id uuid PRIMARY KEY,
            seq bigserial NOT NULL,
            household_id uuid NOT NULL REFERENCES households (id),
            channel text NOT NULL
                CHECK (channel IN ('email', 'whatsapp', 'signal', 'telegram', 'hand_delivery', 'post_courier')),
            mode text CHECK (mode IN ('personal', 'bulk')),
            sender_id uuid NOT NULL REFERENCES users (id),
            contact_id uuid REFERENCES contacts (id),
            language text NOT NULL CHECK (language IN ('en', 'kn', 'ta', 'hi')),
            message_version text NOT NULL,
            send_run_id uuid,
            client_id uuid NOT NULL UNIQUE,
            sending_account text CHECK (sending_account IN ('wedding_domain', 'gmail')),
            email_stream text,
            provider text,
            provider_message_id text,
            status text NOT NULL CHECK (status IN {_STATUSES}),
            status_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL,
            CONSTRAINT dispatch_mode_by_channel
                CHECK ((mode IS NULL) = (channel IN ('hand_delivery', 'post_courier'))),
            CONSTRAINT dispatch_bulk_fields CHECK (
                mode = 'bulk'
                OR (sending_account IS NULL AND email_stream IS NULL AND provider IS NULL AND provider_message_id IS NULL)
            )
        );
        CREATE INDEX invitation_dispatches_household ON invitation_dispatches (household_id, created_at DESC, seq DESC);
        CREATE INDEX invitation_dispatches_provider ON invitation_dispatches (provider, provider_message_id)
            WHERE provider_message_id IS NOT NULL;
        CREATE TABLE dispatch_ceremonies (
            dispatch_id uuid NOT NULL REFERENCES invitation_dispatches (id),
            ceremony_id uuid NOT NULL REFERENCES ceremonies (id),
            position integer NOT NULL,  -- programme order as the message listed them
            PRIMARY KEY (dispatch_id, ceremony_id)
        );
        CREATE TABLE dispatch_assets (
            dispatch_id uuid NOT NULL REFERENCES invitation_dispatches (id),
            asset_id uuid NOT NULL REFERENCES ceremony_assets (id),
            how text NOT NULL CHECK (how IN ('attached', 'linked')),
            PRIMARY KEY (dispatch_id, asset_id)
        );
        CREATE TABLE dispatch_status_events (
            id uuid PRIMARY KEY,
            seq bigserial NOT NULL,
            dispatch_id uuid NOT NULL REFERENCES invitation_dispatches (id),
            status text NOT NULL CHECK (status IN {_STATUSES}),
            at timestamptz NOT NULL,
            source text NOT NULL CHECK (source IN ('tap', 'sender', 'provider')),
            provider_event_id text UNIQUE,
            detail_code text CHECK (detail_code ~ '^[a-z0-9_]{{1,40}}$')
        );
        CREATE INDEX dispatch_status_events_dispatch ON dispatch_status_events (dispatch_id, seq);
        """
    )
