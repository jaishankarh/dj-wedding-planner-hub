"""Staff sign-in: users, one-time codes, code rate-limit hits and sessions.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    # Staff only; Guests are never Users. What a Role means belongs to Spec 1.1.
    op.execute(
        """
        CREATE TABLE users (
            id uuid PRIMARY KEY,
            name text NOT NULL,
            email text NOT NULL,
            role text NOT NULL CHECK (role IN ('super_admin', 'admin', 'inviter', 'coordinator')),
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE UNIQUE INDEX users_email_lower_key ON users (lower(email));
        CREATE UNIQUE INDEX users_one_super_admin ON users (role) WHERE role = 'super_admin';
        """
    )
    # One-Time Codes for any purpose and opaque subject (staff sign-in is the first user).
    # Only a keyed hash of the digits is stored, never the digits.
    op.execute(
        """
        CREATE TABLE one_time_codes (
            id uuid PRIMARY KEY,
            purpose text NOT NULL,
            subject text NOT NULL,
            code_hash text NOT NULL,
            created_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            tries integer NOT NULL DEFAULT 0,
            used_at timestamptz,
            voided_at timestamptz
        );
        CREATE INDEX one_time_codes_subject ON one_time_codes (purpose, subject, created_at);
        CREATE TABLE code_request_hits (
            id bigserial PRIMARY KEY,
            scope text NOT NULL CHECK (scope IN ('address', 'client')),
            key_hash text NOT NULL,
            hit_at timestamptz NOT NULL
        );
        CREATE INDEX code_request_hits_key ON code_request_hits (scope, key_hash, hit_at);
        """
    )
    # Only a SHA-256 hash of the 256-bit token is stored.
    op.execute(
        """
        CREATE TABLE sessions (
            id uuid PRIMARY KEY,
            user_id uuid NOT NULL REFERENCES users (id),
            token_hash text NOT NULL UNIQUE,
            device_label text NOT NULL,
            created_at timestamptz NOT NULL,
            last_seen_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            ended_at timestamptz,
            ended_reason text
        );
        CREATE INDEX sessions_user ON sessions (user_id);
        """
    )
