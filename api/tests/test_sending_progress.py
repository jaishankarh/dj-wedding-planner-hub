"""Sending progress for Admins, over the HTTP API (Spec 4.4, #218): Invitation status counts overall
and per Proposer, and the Households behind each count. Against a real PostgreSQL with the seed
wedding; Bulk statuses are written through the Dispatch module, as Spec 4.5 does."""

import json
import uuid

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from conftest import roles_env
from wedding_api import logs
from wedding_api.db import create_engine
from wedding_api.dispatch import Dispatches
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_contacts, staff_id

CAST = build_cast()
CONTACTS = household_contacts(CAST)
STATUSES = ("not_sent", "queued", "sent", "delivered", "bounced")


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


@pytest.fixture
def log(dev_db, clock):
    engine = create_engine(roles_env(dev_db)["database_url"])
    yield Dispatches(engine, clock)
    engine.dispose()


def progress(person):
    response = person.get("/api/sending-progress")
    assert response.status_code == 200, response.text
    return response.json()


def listed(person, **params):
    response = person.get("/api/sending-progress/households", params={"limit": 200, **params})
    assert response.status_code == 200, response.text
    return response.json()


def assert_counts_equal_lists(person):
    seen = progress(person)
    everyone = listed(person)
    assert seen["total"]["households"] == everyone["total"] == sum(seen["total"][s] for s in STATUSES)
    for status in STATUSES:
        opened = listed(person, status=status)
        assert opened["total"] == seen["total"][status] == len(opened["households"])
        assert {h["invitation_status"]["status"] for h in opened["households"]} <= {status}
    for row in seen["proposers"]:
        for status in STATUSES:
            opened = listed(person, status=status, proposer_id=row["proposer"]["id"])
            assert opened["total"] == row[status], (row["proposer"]["name"], status)
            assert {h["proposer"]["id"] for h in opened["households"]} <= {row["proposer"]["id"]}
    for key in (*STATUSES, "households"):
        assert sum(r[key] for r in seen["proposers"]) == seen["total"][key]
    return seen


def test_counts_overall_and_per_proposer_equal_the_lists_they_open(who):
    seen = assert_counts_equal_lists(who("super-admin"))

    assert seen["total"]["sent"] >= 3  # the seed's Personal sends
    assert seen["total"]["not_sent"] > 0
    assert len(seen["proposers"]) > 1


def bulk_dispatch(log, household, final):
    contact = next(c for c in CONTACTS[household.key] if c.kind == "email")
    made = log.record(
        household_id=household.id, channel="email", mode="bulk", sender_id=staff_id("admin-1"),
        contact_id=contact.id, ceremonies=[ceremony_id("reception")], assets=[], language="en",
        message_version="0123456789ab", client_id=uuid.uuid4(), sending_account="wedding_domain",
        email_stream="invitations", provider="ses", status="queued",
    )
    for number, status in enumerate(final):
        log.record_status(made.id, status, at=log._clock(), source="provider", provider_event_id=f"{household.key}-{number}")


def test_bulk_statuses_written_through_the_dispatch_module_are_counted(who, log):
    boss = who("super-admin")
    before = progress(boss)["total"]
    unsent = {h["id"] for h in listed(boss, status="not_sent")["households"]}
    queued, delivered, bounced, handed = [
        h for h in CAST.households if str(h.id) in unsent and any(c.kind == "email" for c in CONTACTS[h.key])
    ][:4]
    bulk_dispatch(log, queued, ())
    bulk_dispatch(log, delivered, ("handed_over", "delivered"))
    bulk_dispatch(log, bounced, ("handed_over", "bounced"))
    bulk_dispatch(log, handed, ("handed_over",))

    after = assert_counts_equal_lists(boss)["total"]

    assert {s: after[s] - before[s] for s in STATUSES} == {"not_sent": -4, "queued": 1, "sent": 1, "delivered": 1, "bounced": 1}
    assert str(bounced.id) in {h["id"] for h in listed(boss, status="bounced")["households"]}


def test_a_holder_without_reach_every_household_sees_only_their_reach(who):
    # Admins hold Reach every Household by default, so narrow reach is shown with a granted Inviter.
    boss, holder = who("super-admin"), who("inviter-1")
    granted = boss.post(f"/api/access/people/{staff_id('inviter-1')}/grants", json={"permission": "manage_invitations"})
    assert granted.status_code in (200, 201), granted.text

    seen = assert_counts_equal_lists(holder)

    circle = {h["id"] for h in holder.get("/api/circle?limit=200").json()["households"]}
    assert {h["id"] for h in listed(holder)["households"]} == circle
    assert 0 < seen["total"]["households"] == len(circle) < progress(boss)["total"]["households"]
    other = listed(boss, proposer_id=str(staff_id("inviter-2")))["households"]
    outside = [h for h in other if h["id"] not in circle]
    assert outside
    assert listed(holder, proposer_id=str(staff_id("inviter-2")))["total"] == len(other) - len(outside)


@pytest.mark.parametrize("path", ["/api/sending-progress", "/api/sending-progress/households"])
def test_only_manage_invitations_holders_see_sending_progress(who, make_client, path):
    for key in ("inviter-1", "coordinator-1"):
        response = who(key).get(path)
        assert response.status_code == 403, key
        assert response.json()["error"] == "forbidden"
    assert make_client().get(path).status_code == 401


@pytest.mark.parametrize(
    ("query", "field"),
    [("status=opened", "status"), ("proposer_id=nope", "proposer_id"), ("limit=0", "limit"), ("offset=-1", "offset")],
)
def test_a_bad_filter_is_refused(who, query, field):
    response = who("admin-1").get(f"/api/sending-progress/households?{query}")

    assert response.status_code == 422
    assert list(response.json()["fields"]) == [field]


def test_the_list_pages(who):
    admin = who("admin-1")
    first = listed(admin, limit=2)
    second = listed(admin, limit=2, offset=2)

    assert len(first["households"]) == len(second["households"]) == 2
    assert first["total"] == second["total"] > 4
    assert {h["id"] for h in first["households"]}.isdisjoint({h["id"] for h in second["households"]})


def test_no_guest_or_household_name_reaches_the_logs(who):
    lines = []
    admin = who("admin-1")
    with logs.watch(lambda line: lines.append(json.dumps(line))):
        progress(admin)
        names = [h["name"] for h in listed(admin)["households"]]
    written = "\n".join(lines)
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["phone"], *names):
        assert secret not in written
