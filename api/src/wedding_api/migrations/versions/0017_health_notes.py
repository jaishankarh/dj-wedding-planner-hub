"""Health Notes, their Consents and the Health Note view log (Spec 2.4, #147).

Revision ID: 0017
Revises: 0016

New tables only, so the previous API version still works. Only the Health Notes module
(`health_notes.py`) reads or writes `health_notes` and `health_note_views` (a test checks).

- `consents`: the minimal Consent store (ADR-024) that Spec 4.1 extends with more kinds and the
  link flows. One row per Consent given: its kind (`health_note` only, for now), its subject (a
  Guest or a Household, exactly one), who gave it (a Guest, as `self` or `guardian`), who relayed
  it (the staff User; required when given `staff_on_behalf`, null when given on a `link`), the
  wording key and version shown, when. Withdrawal keeps the row and fills `withdrawn_at`,
  `withdrawn_by` (null when no person did it, e.g. a purge by the ops entrypoint) and
  `withdrawn_how`: `withdrawn` (asked for), `replaced` (a new note with a new Consent),
  `guest_removed` (its Guest or Household was removed) or `purged` (the post-wedding purge).
- `health_notes`: one live note per Guest. `sealed` holds the conditions and the note together,
  sealed by the sealed data provider with purpose `health_notes` and bound to the Guest; there is
  no plaintext column and no condition flag in clear, so no query can count conditions.
- `health_note_views`: append-only; one row per look at one Guest's note (`guest_page` or
  `list`), with viewer and time. It records access, not content, so it outlives withdrawal and
  the purge until Wind-down Closed deletes all data (Spec 9.2).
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
        CREATE TABLE consents (
            id uuid PRIMARY KEY,
            kind text NOT NULL CHECK (kind IN ('health_note')),
            subject_guest_id uuid REFERENCES guests (id),
            subject_household_id uuid REFERENCES households (id),
            given_by_guest_id uuid NOT NULL REFERENCES guests (id),
            given_as text NOT NULL CHECK (given_as IN ('self', 'guardian')),
            relayed_by uuid REFERENCES users (id),
            given_via text NOT NULL CHECK (given_via IN ('staff_on_behalf', 'link')),
            wording_key text NOT NULL CHECK (length(wording_key) BETWEEN 1 AND 100),
            wording_version integer NOT NULL CHECK (wording_version >= 1),
            given_at timestamptz NOT NULL DEFAULT now(),
            withdrawn_at timestamptz,
            withdrawn_by uuid REFERENCES users (id),
            withdrawn_how text CHECK (withdrawn_how IN ('withdrawn', 'replaced', 'guest_removed', 'purged')),
            CONSTRAINT consents_one_subject CHECK ((subject_guest_id IS NULL) <> (subject_household_id IS NULL)),
            CONSTRAINT consents_relayed_when_on_behalf CHECK ((given_via = 'staff_on_behalf') = (relayed_by IS NOT NULL)),
            CONSTRAINT consents_withdrawn_whole CHECK ((withdrawn_at IS NULL) = (withdrawn_how IS NULL))
        );
        CREATE INDEX consents_subject_guest ON consents (subject_guest_id);

        CREATE TABLE health_notes (
            guest_id uuid PRIMARY KEY REFERENCES guests (id),
            sealed bytea NOT NULL,
            consent_id uuid NOT NULL UNIQUE REFERENCES consents (id),
            entered_by uuid NOT NULL REFERENCES users (id),
            entered_at timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE health_note_views (
            seq bigserial PRIMARY KEY,
            viewer_id uuid NOT NULL REFERENCES users (id),
            guest_id uuid NOT NULL REFERENCES guests (id),
            via text NOT NULL CHECK (via IN ('guest_page', 'list')),
            viewed_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX health_note_views_guest ON health_note_views (guest_id, seq DESC);
        CREATE INDEX health_note_views_viewer ON health_note_views (viewer_id, seq DESC);
        """
    )
