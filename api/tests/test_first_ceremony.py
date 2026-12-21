"""C, the first Ceremony (Spec 3.1, #187), through the HTTP API against real PostgreSQL and the seed
wedding. The test clock says 4 Jan 2027. C is the earliest date among dated Ceremonies not removed;
Age Groups are worked out against it on every read, so a confirmed Schedule Change moves them with no
write to any Guest."""

import re
from pathlib import Path

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import ceremonies
from wedding_api.db import create_engine
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast

KNOWN_HOUSEHOLD = build_cast("standard").households[0]
KNOWN_GUEST_ID = str(next(g.id for g in KNOWN_HOUSEHOLD.guests if g.key == KNOWN_SEED_GUEST["key"]))
BEACH = str(ceremony_id("beach-party"))
RECEPTION = str(ceremony_id("reception"))
SRC = Path(__file__).resolve().parents[1] / "src" / "wedding_api"


@pytest.fixture
def boss(make_client):
    c = make_client()
    sign_in_as(c, "super-admin")
    return c


def schedule(boss, ceremony, **changes):
    """The Super Admin proposes and confirms a Schedule Change (seeing its reach)."""
    change = boss.post(f"/api/ceremonies/{ceremony}/schedule-changes", json=changes)
    assert change.status_code == 201, change.text
    change_id = change.json()["id"]
    reach = boss.get(f"/api/schedule-changes/{change_id}/preview").json()["reach"]
    confirmed = boss.post(f"/api/schedule-changes/{change_id}/confirm", json={"reach_seen": reach})
    assert confirmed.status_code == 200, confirmed.text


def first(boss):
    return boss.get("/api/ceremonies").json()["first_ceremony_date"]


def age_group(boss):
    household = boss.get(f"/api/households/{KNOWN_HOUSEHOLD.id}").json()
    return next(g["age_group"] for g in household["guests"] if g["id"] == KNOWN_GUEST_ID)


def guest_row(dev_db):
    """The Guest's row with its row version: any write to it changes xmin."""
    return query(dev_db, f"SELECT xmin::text, * FROM guests WHERE id = '{KNOWN_GUEST_ID}'")


def test_a_seed_guest_turning_18_before_a_newly_confirmed_c_changes_age_group_with_no_guest_write(boss, dev_db):
    query(dev_db, "UPDATE ceremonies SET date = NULL, start_time = NULL")  # every Ceremony Date to be announced
    query(dev_db, f"UPDATE guests SET birth_date = '2009-02-20', stated_age = NULL WHERE id = '{KNOWN_GUEST_ID}'")
    before = guest_row(dev_db)
    assert first(boss) is None
    assert age_group(boss) == "teen"  # 17 today, the reference date while there is no C

    schedule(boss, BEACH, date="2027-03-01")  # C appears; the Guest is 18 by then
    assert first(boss) == "2027-03-01"
    assert age_group(boss) == "adult"

    schedule(boss, RECEPTION, date="2027-02-10")  # an earlier Ceremony becomes C
    assert first(boss) == "2027-02-10"
    assert age_group(boss) == "teen"

    schedule(boss, RECEPTION, date=None)  # clearing the earliest date moves C back
    assert first(boss) == "2027-03-01"
    assert age_group(boss) == "adult"

    assert guest_row(dev_db) == before


def test_a_date_to_be_announced_ceremony_never_holds_c_back_and_the_count_says_how_many(boss, dev_db):
    listing = boss.get("/api/ceremonies").json()
    assert listing["first_ceremony_date"] == "2027-02-13"  # the seed's Mehendi, though the Haldi has no date
    assert listing["undated_count"] == 2 == sum(1 for c in listing["ceremonies"] if not c["dated"])


def test_is_dated_answers_per_ceremony_through_the_read_interface(dev_db):
    engine = create_engine(dev_db)
    with engine.connect() as conn:
        assert ceremonies.is_dated(conn, ceremony_id("muhurtham")) is True
        assert ceremonies.is_dated(conn, ceremony_id("beach-party")) is False
        assert ceremonies.is_dated(conn, ceremony_id("no-such-ceremony")) is False
    query(dev_db, f"UPDATE ceremonies SET removed_at = now(), removed_by = created_by WHERE id = '{ceremony_id('muhurtham')}'")
    with engine.connect() as conn:
        assert ceremonies.is_dated(conn, ceremony_id("muhurtham")) is False  # a removed Ceremony isn't on the programme
    engine.dispose()


def test_no_module_but_the_ceremonies_owners_queries_the_ceremony_tables():
    owners = {"ceremonies.py", "schedule_changes.py", "seed_ceremonies.py", "seed.py"}
    table = re.compile(r"\b(FROM|JOIN|INTO|UPDATE|TABLE)\s+(ceremonies|ceremony_kinds|ceremony_kind_history|schedule_changes)\b", re.I)
    offenders = [
        p.name
        for p in SRC.glob("*.py")
        if p.name not in owners and table.search(p.read_text())
    ]
    assert offenders == []
