"""Privacy Notice Consents on links (Spec 4.1, #207; ADR-024).

Revision ID: 0049
Revises: 0048

Expand only, so the previous API version still works (it writes only `health_note` Consents, with a
person and no language). Extends Spec 2.4's `consents`:

- kinds: `privacy_notice`, and `guardian` and `id_proof` for the tickets that follow;
- `given_via`: `household_link`, `guest_link`, `card_qr`;
- `language`: the language the wording was shown in (required for a Privacy Notice);
- `given_by_guest_id` and `given_as` may be null, for a Privacy Notice only: a Household Link's
  acceptance is the Household's, and names no person;
- at most one live Privacy Notice Consent per subject and version.
"""

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE consents
            ADD COLUMN language text CHECK (language IN ('en', 'kn', 'ta', 'hi')),
            ALTER COLUMN given_by_guest_id DROP NOT NULL,
            ALTER COLUMN given_as DROP NOT NULL,
            DROP CONSTRAINT consents_kind_check,
            ADD CONSTRAINT consents_kind_check
                CHECK (kind IN ('health_note', 'privacy_notice', 'guardian', 'id_proof')),
            DROP CONSTRAINT consents_given_via_check,
            ADD CONSTRAINT consents_given_via_check
                CHECK (given_via IN ('staff_on_behalf', 'link', 'household_link', 'guest_link', 'card_qr')),
            ADD CONSTRAINT consents_given_by_a_person
                CHECK (kind = 'privacy_notice' OR (given_by_guest_id IS NOT NULL AND given_as IS NOT NULL)),
            ADD CONSTRAINT consents_notice_language CHECK (kind <> 'privacy_notice' OR language IS NOT NULL);

        CREATE INDEX consents_subject_household ON consents (subject_household_id);
        CREATE UNIQUE INDEX consents_one_live_notice_household ON consents (subject_household_id, wording_version)
            WHERE kind = 'privacy_notice' AND withdrawn_at IS NULL;
        CREATE UNIQUE INDEX consents_one_live_notice_guest ON consents (subject_guest_id, wording_version)
            WHERE kind = 'privacy_notice' AND withdrawn_at IS NULL;
        """
    )
