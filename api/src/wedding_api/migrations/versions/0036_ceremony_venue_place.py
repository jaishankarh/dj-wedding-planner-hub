"""A Ceremony's venue Place through the Schedule Change (Spec 6.1, #308).

Revision ID: 0036
Revises: 0035

Additive columns only (nullable, no default needed), so the previous API version still works.

- `ceremonies.venue_place_id`: the venue as a Place (a `shared` Place), beside the venue text.
- `schedule_changes.against_venue_place_id`: the venue Place the change was proposed against.
  A proposed venue Place travels in the `changes` JSON like any schedule field.
- Neither column holds Guest or Household data, so no eraser registers.
"""

from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None

phase = "expand"


def upgrade(app_env: str) -> None:
    op.execute(
        """
        ALTER TABLE ceremonies ADD COLUMN venue_place_id uuid REFERENCES places (id);
        ALTER TABLE schedule_changes ADD COLUMN against_venue_place_id uuid REFERENCES places (id);
        CREATE INDEX ceremonies_by_venue_place ON ceremonies (venue_place_id) WHERE venue_place_id IS NOT NULL;
        """
    )
