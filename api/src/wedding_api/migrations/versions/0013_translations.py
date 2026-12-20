"""The translation store (Spec 4.2, #164): sources, translations per key and language, correction history.

Revision ID: 0013
Revises: 0012

Additive only (new tables), so the previous API version still works. English is never stored per
language: it is the Catalogue in the repository (`catalogue/en.json`) or, for staff-written fixed text,
the registered source here. `translation_sources` gets one row per catalogue key from the catalogue
sync (#165) and one per registered owner text (`ceremony.<id>.name`, #170); a key gone from the
catalogue is marked retired, never deleted, so the previous Release still finds its text.

`translations` holds, per key and language (`kn`, `ta`, `hi`), the machine text and the hash of the
English it was made from, its state (`machine`, `pending`, `failed`), and an optional Translation
Correction (text, who, when) that wins over the machine text; `english_changed` flags a correction
whose English changed since (#167). `translation_history` keeps every correction and revert.

`edit_translations_rules` is one row: which Roles hold Edit Translations by default (Admin, Inviter
and Coordinator at first). The Super Admin changes it; as with Enter RSVPs, a Role default is never
removed from one person, so taking it from someone means taking their Role out and granting it to
whoever keeps it (#167).
"""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        CREATE TABLE translation_sources (
            key text PRIMARY KEY CHECK (key ~ '^[a-z0-9_]+(\\.[a-z0-9_-]+)+$'),
            english text NOT NULL,
            note text NOT NULL DEFAULT '',
            placeholders text[] NOT NULL DEFAULT '{}',
            legal boolean NOT NULL DEFAULT false,
            origin text NOT NULL DEFAULT 'catalogue',
            owner_id uuid,
            retired_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX translation_sources_owner ON translation_sources (origin, owner_id);

        CREATE TABLE translations (
            key text NOT NULL,
            language text NOT NULL CHECK (language IN ('kn', 'ta', 'hi')),
            machine_text text,
            source_hash text,
            state text NOT NULL DEFAULT 'pending' CHECK (state IN ('machine', 'pending', 'failed')),
            corrected_text text,
            corrected_by uuid REFERENCES users (id),
            corrected_at timestamptz,
            english_changed boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (key, language)
        );

        CREATE TABLE translation_history (
            id bigserial PRIMARY KEY,
            key text NOT NULL,
            language text NOT NULL CHECK (language IN ('kn', 'ta', 'hi')),
            action text NOT NULL CHECK (action IN ('corrected', 'reverted')),
            old_text text,
            new_text text,
            changed_by uuid NOT NULL REFERENCES users (id),
            changed_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX translation_history_key ON translation_history (key, changed_at DESC);

        CREATE TABLE edit_translations_rules (
            id integer PRIMARY KEY CHECK (id = 1),
            default_roles text[] NOT NULL DEFAULT '{admin,inviter,coordinator}'
                CHECK (default_roles <@ ARRAY['admin', 'inviter', 'coordinator']::text[]),
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid REFERENCES users (id)
        );
        INSERT INTO edit_translations_rules (id) VALUES (1);
        """
    )
