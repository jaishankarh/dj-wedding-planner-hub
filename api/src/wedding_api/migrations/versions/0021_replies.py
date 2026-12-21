"""Replies in the Triage Inbox (Spec 5.3, #287).

Revision ID: 0021
Revises: 0020

Additive only, so the previous API version still works.

- `replies`: one free-text email received at a wedding address, filed once per provider message id.
  Matched to exactly one accepted Household by its sender's email Contact, or Unmatched (`household_id`
  null). Its sender, subject and text are personal data (they may hold health details): read through
  the access check only (Handle Replies), never logged, never sent to any AI or Vendor. The columns
  for attaching by hand and the Auto-Reply are here now so later tickets (#290, #292) only write them.
- `reply_attachments` (#293): one row per attachment of a Reply. Images and PDFs up to 10 MB, at most
  10 per Reply, are stored in the private bucket (`object_key`); others are listed by name and type
  only (`object_key` null). File names are personal data too: never logged.
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE replies (
            id uuid PRIMARY KEY,
            provider_message_id text NOT NULL UNIQUE,
            received_at timestamptz NOT NULL,
            sent_at timestamptz,
            from_address text NOT NULL DEFAULT '',
            subject text NOT NULL DEFAULT '',
            text text NOT NULL DEFAULT '',
            text_truncated boolean NOT NULL DEFAULT false,
            message_id text,
            in_reply_to text,
            spam_verdict text NOT NULL DEFAULT 'gray' CHECK (spam_verdict IN ('pass', 'fail', 'gray')),
            spf_verdict text NOT NULL DEFAULT 'gray' CHECK (spf_verdict IN ('pass', 'fail', 'gray')),
            dkim_verdict text NOT NULL DEFAULT 'gray' CHECK (dkim_verdict IN ('pass', 'fail', 'gray')),
            dmarc_verdict text NOT NULL DEFAULT 'gray' CHECK (dmarc_verdict IN ('pass', 'fail', 'gray')),
            match text NOT NULL CHECK (match IN ('matched', 'unmatched_none', 'unmatched_several')),
            household_id uuid REFERENCES households (id),
            attached_by uuid REFERENCES users (id),
            attached_at timestamptz,
            state text NOT NULL DEFAULT 'unread' CHECK (state IN ('unread', 'read', 'resolved', 'not_a_reply')),
            resolved_by uuid REFERENCES users (id),
            resolved_at timestamptz,
            auto_reply text CHECK (auto_reply IN ('none', 'help_only', 'link_and_help')),
            auto_reply_email_id text,
            CHECK ((match = 'matched') = (household_id IS NOT NULL) OR attached_by IS NOT NULL)
        );
        CREATE INDEX replies_queue ON replies (state, received_at DESC);
        CREATE INDEX replies_household ON replies (household_id, received_at DESC) WHERE household_id IS NOT NULL;
        CREATE TABLE reply_attachments (
            id uuid PRIMARY KEY,
            reply_id uuid NOT NULL REFERENCES replies (id),
            position integer NOT NULL,
            object_key text,
            file_name text NOT NULL DEFAULT '',
            content_type text NOT NULL,
            size bigint NOT NULL CHECK (size >= 0),
            UNIQUE (reply_id, position)
        );
        """
    )
