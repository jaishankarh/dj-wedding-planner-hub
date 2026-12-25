"""Revising and finalizing Headcounts, their history and the Super Admin's override (Spec 6c.1, #317),
through the HTTP API against a real PostgreSQL. `counted` is test_headcounts.py's hand count: Expected
is 7 meals (Veg 3, Non-veg 3, Jain 1; adult plates 6, child 1, Infants 1)."""

import json
from datetime import date

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_headcounts import (  # noqa: F401
    add_item, admin, answer, boss, counted, items, new_ceremony, proposal, signed_in,
)
from wedding_api import headcounts, logs
from wedding_api.seed_data import staff_id

SECRET = "zz-note-marker-8c2d caterer asked for a margin"


def split(veg=3, non_veg=3, jain=1, adult=6, child=1, infant=1, no_sugar=2, low_salt=1):
    return {
        "by_diet": {"veg": veg, "non_veg": non_veg, "jain": jain},
        "by_food_need": {"no_sugar": no_sugar, "low_salt": low_salt, "satvik": 0, "vegan": 0},
        "plates": {"adult": adult, "child": child, "infant": infant},
    }


def put(who, item, number, parts=None, **more):
    return who.put(f"/api/headcount-items/{item['id']}/headcount", json={"number": number, "split": parts or split(), **more})


def saved(who, item, number, parts=None, **more):
    done = put(who, item, number, parts, **more)
    assert done.status_code == 200, done.text
    return done.json()


def read(who, item):
    found = who.get(f"/api/headcount-items/{item['id']}/headcount")
    assert found.status_code == 200, found.text
    return found.json()


def history(who, item):
    found = who.get(f"/api/headcount-items/{item['id']}/history")
    assert found.status_code == 200, found.text
    return found.json()["events"]


@pytest.fixture
def lunch(admin, counted):
    return add_item(admin, counted["ceremony"])


def test_a_headcount_is_revised_then_finalized(admin, lunch):
    nothing = {"state": "proposed", "number": None, "split": None, "finalized_at": None, "finalized_by": None,
               "moved_since_finalized": False, "override": None}
    assert read(admin, lunch) == nothing

    draft = saved(admin, lunch, 8, split(veg=4))
    assert draft == read(admin, lunch) == {**nothing, "number": 8, "split": split(veg=4)}
    assert history(admin, lunch) == []  # changes are logged from the first finalizing on

    final = saved(admin, lunch, 7, finalize=True)
    assert (final["state"], final["number"], final["split"]) == ("finalized", 7, split())
    assert final["finalized_at"] and final["finalized_by"]
    [event] = history(admin, lunch)
    assert (event["from"], event["to"], event["note"]) == (None, {"number": 7, "split": split()}, None)
    assert event["by"] == final["finalized_by"] and event["at"]


def test_a_change_after_finalizing_needs_a_note_and_is_logged(admin, boss, lunch):
    saved(admin, lunch, 7, finalize=True)
    for body in ({}, {"note": ""}, {"note": "   "}):
        refused = put(admin, lunch, 9, **body)
        assert refused.status_code == 422, body
        assert refused.json() == {"error": "invalid_request", "fields": {"note": "required"}}
    assert read(admin, lunch)["number"] == 7 and len(history(admin, lunch)) == 1

    changed = saved(boss, lunch, 9, split(veg=5), note="  Two more from Mysuru  ")
    assert (changed["state"], changed["number"]) == ("finalized", 9)
    newest, first = history(admin, lunch)
    assert newest["from"] == {"number": 7, "split": split()} == first["to"]
    assert newest["to"] == {"number": 9, "split": split(veg=5)}
    assert newest["note"] == "Two more from Mysuru"
    assert newest["by"] != first["by"]

    # The same numbers again change nothing: no note asked for, nothing logged.
    assert saved(admin, lunch, 9, split(veg=5))["number"] == 9
    assert len(history(admin, lunch)) == 2


@pytest.mark.parametrize(
    "body, fields",
    [
        ({"number": -1}, {"number": "invalid"}),
        ({"number": 7.5}, {"number": "invalid"}),
        ({"number": True}, {"number": "invalid"}),
        ({"number": 100001}, {"number": "invalid"}),
        ({"number": None}, {"number": "invalid"}),
        ({"split": {}}, {"split": "invalid"}),
        ({"split": {**split(), "by_side": {"bride": 1, "groom": 1}}}, {"split": "invalid"}),
        ({"split": {**split(), "plates": None}}, {"split": "invalid"}),
        ({"split": split(veg="3")}, {"split": "invalid"}),
        ({"split": split(child=-1)}, {"split": "invalid"}),
        ({"finalize": "yes"}, {"finalize": "invalid"}),
        ({"note": 4}, {"note": "invalid"}),
        ({"note": "x" * 201}, {"note": "invalid"}),
        ({"state": "finalized"}, {"state": "unknown"}),
    ],
)
def test_a_wrong_headcount_changes_nothing(admin, lunch, body, fields):
    refused = admin.put(f"/api/headcount-items/{lunch['id']}/headcount", json={"number": 7, "split": split(), **body})
    assert refused.status_code == 422, refused.text
    assert refused.json() == {"error": "invalid_request", "fields": fields}
    assert read(admin, lunch)["number"] is None


def test_only_meals_splits_into_plates(admin, counted):
    chairs = add_item(admin, counted["ceremony"], name="Chairs", kind="seats")
    assert put(admin, chairs, 7).status_code == 422
    assert saved(admin, chairs, 7, {**split(), "plates": None}, finalize=True)["split"]["plates"] is None


def test_an_item_with_a_finalized_headcount_cannot_be_removed(admin, counted):
    item = add_item(admin, counted["ceremony"])
    saved(admin, item, 7, finalize=True)
    refused = admin.delete(f"/api/headcount-items/{item['id']}")
    assert refused.status_code == 409 and refused.json() == {"error": "finalized"}
    assert items(admin, counted["ceremony"]) == [item]

    draft = add_item(admin, counted["ceremony"], name="Dinner")
    saved(admin, draft, 7)  # a draft doesn't hold the Item
    assert admin.delete(f"/api/headcount-items/{draft['id']}").status_code == 204
    for answer_ in (put(admin, draft, 7), admin.get(f"/api/headcount-items/{draft['id']}/headcount")):
        assert answer_.status_code == 404 and answer_.json() == {"error": "not_found"}


# ---- moved since finalized -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "finalized, expected, moved",
    [
        (200, 200, False), (200, 205, False), (200, 195, False), (200, 206, True), (200, 194, True),  # 5 people
        (40, 42, False), (40, 38, False), (40, 43, True), (40, 37, True),  # 5%
        (100, 105, False), (100, 106, True),
        (0, 0, False), (0, 1, True),
    ],
)
def test_moved_means_more_than_5_percent_or_5_people(finalized, expected, moved):
    assert headcounts.moved_since_finalized(finalized, expected) is moved


def test_an_item_whose_expected_moved_away_says_so(admin, boss, counted):
    item = add_item(admin, counted["ceremony"])
    assert saved(admin, item, 7, finalize=True)["moved_since_finalized"] is False  # Expected is 7
    answer(boss, counted["households"]["C"], counted["ceremony"],
           [(counted["guests"][key], "not_attending") for key in ("C1", "C2", "C3", "C4")])
    assert read(admin, item)["moved_since_finalized"] is True  # Expected fell to 5


def test_status_lists_each_item_finalized_or_not_and_moved(admin, boss, counted, dev_db):
    ceremony = counted["ceremony"]
    done = add_item(admin, ceremony)
    moved = add_item(admin, ceremony, name="Dinner")
    draft = add_item(admin, ceremony, name="Chairs", kind="seats")
    gone = add_item(admin, ceremony, name="Gone")
    saved(admin, done, 7, finalize=True)
    saved(admin, moved, 20, finalize=True)
    saved(admin, draft, 4, {**split(), "plates": None})
    assert admin.delete(f"/api/headcount-items/{gone['id']}").status_code == 204

    def told(item, finalized, number, moved_):
        return {"item_id": item["id"], "ceremony_id": ceremony, "finalized": finalized, "number": number,
                "moved_since_finalized": moved_}

    engine = admin.app.state.engine
    today = date(2026, 12, 25)  # only dates Age Groups while no Ceremony is dated
    with engine.connect() as conn:
        one = headcounts.status(conn, today, ceremony)
        every = headcounts.status(conn, today)
    # The clock is fixed, so the three were made at the same moment: by name.
    assert one == [told(draft, False, None, False), told(moved, True, 20, True), told(done, True, 7, False)]
    assert [row for row in every if row["ceremony_id"] == ceremony] == one
    assert len(every) > len(one)  # the seed's Items, not finalized

    listed = admin.get(f"/api/ceremonies/{ceremony}/headcount-items").json()
    assert listed["status"][moved["id"]] == {"finalized": True, "number": 20, "moved_since_finalized": True, "override": None}
    assert gone["id"] not in listed["status"]


# ---- the Super Admin's override --------------------------------------------------------------------


def override(who, item, number, parts=None, reason=None):
    body = {"kind": "headcount", "target": item["id"], "value": {"number": number, "split": parts or split()}}
    return who.post("/api/overrides", json={**body, **({"reason": reason} if reason else {})})


def test_an_override_locks_the_headcount_until_lifted(admin, boss, lunch):
    saved(admin, lunch, 7, finalize=True)
    made = override(boss, lunch, 12, reason="The groom's grandmother insists")
    assert made.status_code == 201, made.text
    assert made.json()["value_label"].startswith("12")

    marked = read(admin, lunch)
    assert (marked["state"], marked["number"]) == ("finalized", 12)
    assert marked["override"]["since"] and "grandmother" not in json.dumps(marked)
    for body in ({"note": "Back to 7"}, {}, {"finalize": True}):
        refused = put(admin, lunch, 7, **body)
        assert refused.status_code == 409 and refused.json()["error"] == "overridden", body
    assert admin.put(f"/api/headcount-items/{lunch['id']}/headcount", json={}).status_code == 409  # before 422
    assert read(admin, lunch)["number"] == 12

    newest = history(admin, lunch)[0]
    assert (newest["from"]["number"], newest["to"]["number"], newest["note"]) == (7, 12, "Super Admin Override")
    assert "grandmother" not in json.dumps(history(admin, lunch))

    # The Super Admin still may, both ways.
    assert saved(boss, lunch, 13, note="One more")["number"] == 13
    changed = boss.put(f"/api/overrides/headcount/{lunch['id']}", json={"value": {"number": 14, "split": split()}})
    assert changed.status_code == 200, changed.text

    lifted = boss.post(f"/api/overrides/headcount/{lunch['id']}/lift", json={})
    assert lifted.status_code == 200, lifted.text
    assert read(admin, lunch)["override"] is None and read(admin, lunch)["number"] == 14
    assert saved(admin, lunch, 7, note="Back to 7")["number"] == 7
    events = boss.get(f"/api/overrides/history?kind=headcount&target={lunch['id']}").json()["events"]
    assert [e["event"] for e in events] == ["lifted", "changed", "overridden"]


def test_overriding_a_headcount_not_yet_finalized_finalizes_it(admin, boss, lunch):
    saved(admin, lunch, 8)
    assert override(boss, lunch, 9).status_code == 201
    assert read(admin, lunch)["state"] == "finalized"
    assert [e["to"]["number"] for e in history(admin, lunch)] == [9]
    refused = boss.delete(f"/api/headcount-items/{lunch['id']}")
    assert refused.status_code == 409 and refused.json() == {"error": "finalized"}


def test_an_override_of_a_wrong_value_or_item_changes_nothing(boss, admin, lunch):
    for value in ({}, {"number": 9}, {"number": -1, "split": split()}, {"number": 9, "split": {**split(), "plates": None}}):
        refused = boss.post("/api/overrides", json={"kind": "headcount", "target": lunch["id"], "value": value})
        assert refused.status_code == 422 and refused.json() == {"error": "invalid_value"}, value
    nowhere = boss.post("/api/overrides", json={"kind": "headcount", "target": "nonsense", "value": {"number": 1, "split": split()}})
    assert nowhere.status_code == 404
    assert read(admin, lunch)["state"] == "proposed"


# ---- the Item of a finalized or overridden Headcount ------------------------------------------------


def vendor_serving(boss, ceremony, name):
    made = boss.post("/api/vendors", json={"name": name, "kind": "caterer"})
    assert made.status_code == 201, made.text
    done = boss.put(f"/api/vendors/{made.json()['id']}/ceremonies", json={"ceremony_ids": [ceremony]})
    assert done.status_code == 200, done.text
    return made.json()["id"]


def patch(who, item, **body):
    return who.patch(f"/api/headcount-items/{item['id']}", json=body)


def test_an_overridden_item_is_edited_or_removed_by_the_super_admin_only(admin, boss, counted):
    item = add_item(admin, counted["ceremony"])
    vendor = vendor_serving(boss, counted["ceremony"], "Locked Kitchen")
    assert override(boss, item, 9).status_code == 201

    for answer_ in (
        patch(admin, item, name="Other"), patch(admin, item, vendor_id=vendor), patch(admin, item, nonsense=1),
        admin.delete(f"/api/headcount-items/{item['id']}"),
    ):
        assert answer_.status_code == 409 and answer_.json()["error"] == "overridden", answer_.text
    assert items(admin, counted["ceremony"]) == [item]

    assert patch(boss, item, vendor_id=vendor).status_code == 200


def test_a_finalized_item_takes_its_first_vendor_and_no_other_change(admin, boss, counted):
    ceremony = counted["ceremony"]
    one, two = vendor_serving(boss, ceremony, "First"), vendor_serving(boss, ceremony, "Second")
    chairs = add_item(admin, ceremony, name="Chairs", kind="seats")
    saved(admin, chairs, 7, {**split(), "plates": None}, finalize=True)

    for body in ({"name": "Benches"}, {"include_infants": True}, {"vendor_id": one, "name": "Benches"}):
        refused = patch(admin, chairs, **body)
        assert refused.status_code == 409 and refused.json() == {"error": "finalized"}, body
    assert items(admin, ceremony) == [chairs]

    linked = patch(admin, chairs, name="Chairs", include_infants=False, vendor_id=one)  # nothing else changes
    assert linked.status_code == 200, linked.text
    assert linked.json() == {**chairs, "vendor_id": one}
    for body in ({"vendor_id": two}, {"vendor_id": None}):
        refused = patch(boss, chairs, **body)
        assert refused.status_code == 409 and refused.json() == {"error": "finalized"}, body
    assert patch(admin, chairs, vendor_id=one).status_code == 200  # the same again changes nothing
    assert items(admin, ceremony) == [{**chairs, "vendor_id": one}]


# ---- access and logs -------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["inviter-1", "coordinator-1", None])
def test_without_manage_headcounts_every_route_refuses_before_the_override(make_client, admin, boss, lunch, who):
    assert override(boss, lunch, 9).status_code == 201
    person = make_client() if who is None else signed_in(make_client, who)
    base = f"/api/headcount-items/{lunch['id']}"
    for answer_ in (put(person, lunch, 1), person.get(f"{base}/headcount"), person.get(f"{base}/history")):
        assert answer_.status_code == (401 if who is None else 403)
    assert read(admin, lunch)["number"] == 9


def test_logs_carry_ids_and_numbers_never_notes(admin, counted):
    item = add_item(admin, counted["ceremony"], name="Secret thali")
    lines = []
    with logs.watch(lines.append):
        saved(admin, item, 7)
        saved(admin, item, 7, finalize=True)
        saved(admin, item, 8, note=SECRET)
        history(admin, item)
        put(admin, item, 9)
    said = [line for line in lines if line["event"].startswith("headcount")]
    assert [(line["event"], line.get("count")) for line in said] == [
        ("headcount revised", 7), ("headcount finalized", 7), ("headcount changed", 8), ("headcount refused", None),
    ]
    assert all(line["headcount_item"] == item["id"] for line in said[:-1])
    everything = json.dumps(lines)
    assert "zz-note-marker" not in everything and "thali" not in everything
