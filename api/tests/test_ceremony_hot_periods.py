"""Ceremony days as Hot Periods by default (Spec 4.5, #193), through the HTTP API against a real
PostgreSQL with the seed wedding and the fake scheduler. Test clock: 4 Jan 2027, 09:00 UTC."""

from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import ceremony_hot_periods
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import staff_id

BEACH = str(ceremony_id("beach-party"))  # Date to be announced in the seed
MUHURTHAM = str(ceremony_id("muhurtham"))  # 14 Feb 2027 in the seed
HALDI = str(ceremony_id("haldi"))  # Date to be announced, with a proposal waiting


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


@pytest.fixture
def admin(make_client):
    return signed_in(make_client, "admin-1")


def scheduler(person):
    return person.app.state.providers.scheduler


def listed(person):
    return person.get("/api/hot-periods").json()["hot_periods"]


def default_of(person, ceremony):
    found = [h for h in listed(person) if h["ceremony_id"] == ceremony]
    assert len(found) <= 1
    return found[0] if found else None


def propose_and_confirm(admin, boss, ceremony, confirm=True, **fields):
    made = admin.post(f"/api/ceremonies/{ceremony}/schedule-changes", json={"reason": "Fixed by the families", **fields})
    assert made.status_code == 201, made.text
    if not confirm:
        return made
    change = made.json()["id"]
    seen = boss.get(f"/api/schedule-changes/{change}/preview").json()["reach"]
    done = boss.post(f"/api/schedule-changes/{change}/confirm", json={"reach_seen": seen})
    assert done.status_code == 200, done.text
    return done


# ---- A dated Ceremony has its default ------------------------------------------------------------


def test_the_seed_wedding_has_a_default_for_each_dated_ceremony_and_none_for_the_rest(admin):
    defaults = {h["ceremony_id"]: h for h in listed(admin) if h["ceremony_id"]}

    assert set(defaults) == {str(ceremony_id(k)) for k in ("mehendi", "muhurtham", "reception")}
    muhurtham = defaults[MUHURTHAM]
    assert (muhurtham["starts_at"], muhurtham["ends_at"]) == ("2027-02-14T06:00+05:30", "2027-02-14T23:59+05:30")
    assert (muhurtham["ceremony_name"], muhurtham["enabled"]) == ("Muhurtham", True)


def test_a_first_date_confirmed_gives_the_default_and_its_schedule(admin, boss):
    assert default_of(admin, BEACH) is None

    propose_and_confirm(admin, boss, BEACH, date="2027-02-17", start_time="18:30")

    made = default_of(admin, BEACH)
    assert (made["starts_at"], made["ends_at"]) == ("2027-02-17T06:00+05:30", "2027-02-17T23:59+05:30")
    assert (made["ceremony_name"], made["enabled"], made["schedule"]) == ("Beach Party", True, "in_place")
    schedule = scheduler(admin).schedules()[made["schedule_name"]]
    assert schedule["starts_at"] == "2027-02-17T00:30:00+00:00"
    assert schedule["ends_at"] == "2027-02-17T18:29:00+00:00"


def test_a_proposed_change_moves_nothing(admin, boss):
    before = default_of(admin, MUHURTHAM)
    schedules = dict(scheduler(admin).schedules())

    propose_and_confirm(admin, boss, MUHURTHAM, confirm=False, date="2027-02-20")

    assert default_of(admin, MUHURTHAM) == before
    assert scheduler(admin).schedules() == schedules


# ---- A confirmed Schedule Change moves it --------------------------------------------------------


def test_a_confirmed_date_change_moves_the_hot_period_and_its_schedule(admin, boss):
    propose_and_confirm(admin, boss, MUHURTHAM, date="2027-02-20")

    moved = default_of(admin, MUHURTHAM)
    assert (moved["starts_at"], moved["ends_at"], moved["schedule"]) == ("2027-02-20T06:00+05:30", "2027-02-20T23:59+05:30", "in_place")
    assert scheduler(admin).schedules()[moved["schedule_name"]]["starts_at"] == "2027-02-20T00:30:00+00:00"


def test_changed_hours_survive_a_move(admin, boss):
    hot = default_of(admin, MUHURTHAM)
    assert admin.patch(f"/api/hot-periods/{hot['id']}", json={"starts_at": "2027-02-14T05:00", "ends_at": "2027-02-14T22:00"}).status_code == 200

    propose_and_confirm(admin, boss, MUHURTHAM, date="2027-02-20")

    moved = default_of(admin, MUHURTHAM)
    assert (moved["starts_at"], moved["ends_at"]) == ("2027-02-20T05:00+05:30", "2027-02-20T22:00+05:30")


def test_switching_it_off_deletes_the_schedule_and_it_stays_off_across_a_move(admin, boss):
    propose_and_confirm(admin, boss, MUHURTHAM, date="2027-02-15")  # puts it in place
    hot = default_of(admin, MUHURTHAM)
    assert hot["schedule_name"] in scheduler(admin).schedules()

    off = admin.patch(f"/api/hot-periods/{hot['id']}", json={"enabled": False})
    assert off.status_code == 200
    assert hot["schedule_name"] not in scheduler(admin).schedules()

    propose_and_confirm(admin, boss, MUHURTHAM, date="2027-02-20")

    still = default_of(admin, MUHURTHAM)
    assert (still["enabled"], still["state"], still["schedule"]) == (False, "off", "deleted")
    assert still["starts_at"] == "2027-02-20T06:00+05:30"
    assert still["schedule_name"] not in scheduler(admin).schedules()


# ---- Date to be announced and removal ------------------------------------------------------------


def test_date_to_be_announced_deletes_the_default_and_its_schedule(admin, boss):
    propose_and_confirm(admin, boss, MUHURTHAM, date="2027-02-15")
    hot = default_of(admin, MUHURTHAM)

    propose_and_confirm(admin, boss, MUHURTHAM, date=None, start_time=None)

    assert default_of(admin, MUHURTHAM) is None
    assert hot["schedule_name"] not in scheduler(admin).schedules()


def test_a_removed_ceremony_loses_its_default_and_schedule(admin, boss, clock):
    propose_and_confirm(admin, boss, MUHURTHAM, date="2027-02-15")
    hot = default_of(admin, MUHURTHAM)
    engine = admin.app.state.engine
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE ceremonies SET removed_at = now(), removed_by = :by WHERE id = :id"), {"id": MUHURTHAM, "by": staff_id("admin-2")})

    ceremony_hot_periods.sync(engine, scheduler(admin), MUHURTHAM, SimpleNamespace(id=staff_id("admin-1")), clock())

    assert default_of(admin, MUHURTHAM) is None
    assert hot["schedule_name"] not in scheduler(admin).schedules()


def test_a_scheduler_that_refuses_leaves_the_move_saved_and_not_in_place(admin, boss, monkeypatch):
    from wedding_api.providers import ProviderError

    def refuse(*args, **kwargs):
        raise ProviderError("down")

    monkeypatch.setattr(scheduler(boss), "put", refuse)

    propose_and_confirm(admin, boss, MUHURTHAM, date="2027-02-20")

    moved = default_of(admin, MUHURTHAM)
    assert (moved["starts_at"], moved["schedule"]) == ("2027-02-20T06:00+05:30", "not_in_place")


# ---- Access and logs -----------------------------------------------------------------------------


def test_without_manage_hot_periods_the_defaults_are_not_readable(make_client):
    inviter = signed_in(make_client, "inviter-1")

    refused = inviter.get("/api/hot-periods")

    assert refused.status_code == 403
    assert "Muhurtham" not in refused.text


def test_logs_carry_no_ceremony_names(admin, boss, caplog):
    with caplog.at_level("DEBUG"):
        propose_and_confirm(admin, boss, BEACH, date="2027-02-17")

    assert "Beach Party" not in caplog.text
