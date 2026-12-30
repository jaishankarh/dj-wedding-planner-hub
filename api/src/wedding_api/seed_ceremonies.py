"""Seed step: invented Ceremonies for the seed wedding (Spec 3.1, #181, #184).

Both Ceremony Kinds; some dated (C is 13 Feb 2027), some Date to be announced, and one Schedule Change
waiting for the Super Admin (the Haldi's first date, proposed by an Admin). Dev and staging only:
production never runs a seed, and gets just the two Kinds from the migration. Ids are fixed (UUIDv5)
so a second run adds nothing, and a change made in the app survives a re-seed. Added by the seeded
Admin who holds Manage Setup. A seed is not a route: it writes the schedule directly. Never commits.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from . import translations
from .seed_data import SEED_NAMESPACE, staff_id

# (key, name, Kind, date, start time, venue); the city comes from the Kind.
CEREMONIES = [
    ("haldi", "Haldi", "marriage", None, None, None),
    ("mehendi", "Mehendi & Sangeet", "marriage", "2027-02-13", "18:00", "Seed Garden Hall"),
    ("muhurtham", "Muhurtham", "marriage", "2027-02-14", "07:30", "Seed Palace Grounds"),
    ("reception", "Reception", "reception_party", "2027-02-16", "19:00", "Seaside Seed Hall"),
    ("beach-party", "Beach Party", "reception_party", None, None, None),
]
WAITING = {
    "key": "haldi-first-date",
    "ceremony": "haldi",
    "by": "admin-1",
    "reason": "Seed example: the priest fixed the Haldi for the morning before the Mehendi",
    "changes": {"date": "2027-02-13", "start_time": "10:00"},
}
SEED_LINKS = [
    ("photo_album", "https://photos.seed-wedding.invalid/album/muhurtham"),
    ("live_stream", "https://stream.seed-wedding.invalid/live/muhurtham"),
]
PROPOSED_AT = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)  # fixed, in the past


def ceremony_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"ceremony:{key}")


def ceremonies_step(conn: sa.Connection, ctx) -> None:
    for key, name, kind, day, start, venue in CEREMONIES:
        conn.execute(
            sa.text(
                "INSERT INTO ceremonies (id, name, kind, city, date, start_time, venue, created_by)"
                " SELECT :id, :name, :kind, k.default_city, CAST(:day AS date), CAST(:start AS time), :venue, :by"
                " FROM ceremony_kinds k WHERE k.key = :kind AND EXISTS (SELECT 1 FROM users WHERE id = :by)"
                " ON CONFLICT DO NOTHING"
            ),
            {"id": ceremony_id(key), "name": name, "kind": kind, "day": day, "start": start, "venue": venue, "by": staff_id("admin-2")},
        )
    # Each name registered for translation as it stands now (a rename made in the app is kept); the
    # catalogue sync (`translate-catalogue`, run after the seed) translates them (#170).
    for row in conn.execute(
        sa.text("SELECT id, name FROM ceremonies WHERE id = ANY(:ids) AND removed_at IS NULL"),
        {"ids": [ceremony_id(key) for key, *_ in CEREMONIES]},
    ):
        translations.register(conn, "ceremony", row.id, "name", row.name)
    # One proposal waiting, made against the Ceremony's current schedule; skipped if any change exists for it.
    conn.execute(
        sa.text(
            "INSERT INTO schedule_changes (id, ceremony_id, proposed_by, proposed_at, reason, against_date, against_start_time,"
            " against_venue, against_city, changes)"
            " SELECT :id, c.id, :by, :at, :reason, c.date, c.start_time, c.venue, c.city, CAST(:changes AS jsonb)"
            " FROM ceremonies c WHERE c.id = :c AND c.date IS NULL AND c.removed_at IS NULL"
            " AND EXISTS (SELECT 1 FROM users WHERE id = :by)"
            " AND NOT EXISTS (SELECT 1 FROM schedule_changes s WHERE s.ceremony_id = c.id)"
            " ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid5(SEED_NAMESPACE, f"schedule-change:{WAITING['key']}"), "c": ceremony_id(WAITING["ceremony"]),
            "by": staff_id(WAITING["by"]), "at": PROPOSED_AT, "reason": WAITING["reason"], "changes": json.dumps(WAITING["changes"]),
        },
    )

    # Invented External Links on the Muhurtham (a seed is not a route; `.invalid` never resolves). Never overwrites.
    for kind, address in SEED_LINKS:
        conn.execute(
            sa.text(
                "INSERT INTO ceremony_external_links (ceremony_id, kind, url, set_by) SELECT :c, :k, :u, :by"
                " WHERE EXISTS (SELECT 1 FROM ceremonies WHERE id = :c) AND EXISTS (SELECT 1 FROM users WHERE id = :by)"
                " ON CONFLICT DO NOTHING"
            ),
            {"c": ceremony_id("muhurtham"), "k": kind, "u": address, "by": staff_id("admin-1")},
        )


# (key, Ceremony, kind, label, file name, content type): invented sample files, written through the storage provider.
ASSETS = [
    ("muhurtham-card", "muhurtham", "card", "Muhurtham card (sample)", "muhurtham-card.png", "image/png"),
    ("reception-card", "reception", "card", "Reception card (sample)", "reception-card.png", "image/png"),
    ("muhurtham-clip", "muhurtham", "video", "Muhurtham clip (sample)", "muhurtham-clip.mp4", "video/mp4"),
]


def assets_step(conn: sa.Connection, ctx) -> None:
    """Sample Ceremony Assets (Spec 3.2): a card or two and a tiny video, uploaded by the seeded Admin. The files go
    through the storage provider (staging's public bucket gets them on reset-and-seed). Ids and keys are fixed
    (UUIDv5), so a second run adds nothing, and a missing file is put back. Skipped where no storage is configured."""
    from . import ceremony_assets
    from .seed_sample_files import SAMPLE_CARD_PNG, SAMPLE_VIDEO_MP4

    if ctx.storage is None:
        return
    for key, ceremony, kind, label, file_name, content_type in ASSETS:
        ceremony_assets.seed_asset(
            conn, ctx.storage, asset_id=uuid.uuid5(SEED_NAMESPACE, f"ceremony-asset:{key}"), ceremony_id=ceremony_id(ceremony),
            kind=kind, label=label, file_name=file_name, content_type=content_type,
            data=SAMPLE_VIDEO_MP4 if content_type == "video/mp4" else SAMPLE_CARD_PNG, by=staff_id("admin-1"),
            shared=kind == "card",  # the Hero Asset of its Ceremony (Spec 4.4, #216)
        )


def hot_periods_step(conn: sa.Connection, ctx) -> None:
    """The default Hot Period of every dated seed Ceremony (#193); a Ceremony dated later in the app gets its own then."""
    from .ceremony_hot_periods import seed_defaults

    seed_defaults(conn, SEED_NAMESPACE, staff_id("admin-2"))
