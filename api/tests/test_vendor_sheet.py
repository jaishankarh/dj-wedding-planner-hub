"""Vendors per Ceremony, an Item's Vendor link and the Vendor sheet (Spec 6c.1, #325), through the HTTP
API against a real PostgreSQL. `counted` is test_headcounts.py's hand count."""

import csv
import io
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_headcount_finalize import saved, split
from test_headcounts import (  # noqa: F401
    HOUSEHOLDS, add_item, admin, boss, counted, items, new_ceremony, signed_in,
)
from wedding_api import headcounts, logs, vendors
from wedding_api.health_notes import WORDING_VERSION
from wedding_api.seed_data import staff_id

MARKER = "zz-sheet-marker-5be1"


def vendor(boss, name="Sheet Kitchen"):
    made = boss.post("/api/vendors", json={"name": name, "kind": "caterer"})
    assert made.status_code == 201, made.text
    return made.json()


def serve(who, vendor_, *ceremonies):
    done = who.put(f"/api/vendors/{vendor_['id']}/ceremonies", json={"ceremony_ids": list(ceremonies)})
    assert done.status_code == 200, done.text
    return done.json()


def sheet(who, vendor_, ceremony, **params):
    return who.get(f"/api/vendors/{vendor_['id']}/sheet", params={"ceremony": ceremony, **params})


def sheet_rows(who, vendor_, ceremony):
    answered = sheet(who, vendor_, ceremony, format="csv")
    assert answered.status_code == 200, answered.text
    assert answered.headers["content-type"].startswith("text/csv")
    assert answered.headers["content-disposition"] == 'attachment; filename="vendor-sheet.csv"'
    return list(csv.DictReader(io.StringIO(answered.content.decode("utf-8-sig"))))


def test_a_manage_setup_holder_marks_the_ceremonies_a_vendor_serves(boss, admin):
    one, two = new_ceremony(boss, "Serve one"), new_ceremony(boss, "Serve two")
    made = vendor(boss)
    assert made["ceremony_ids"] == []

    assert sorted(serve(boss, made, one, two)["ceremony_ids"]) == sorted([one, two])
    assert sorted(boss.get(f"/api/vendors/{made['id']}").json()["ceremony_ids"]) == sorted([one, two])
    listed = admin.get(f"/api/ceremonies/{one}/headcount-items").json()["vendors"]
    assert listed == [{"id": made["id"], "name": "Sheet Kitchen", "kind": "caterer", "active": True}]

    assert serve(boss, made, two)["ceremony_ids"] == [two]
    assert admin.get(f"/api/ceremonies/{one}/headcount-items").json()["vendors"] == []


def test_an_item_links_only_a_vendor_that_serves_its_ceremony(boss, admin):
    ceremony, other = new_ceremony(boss, "Link one"), new_ceremony(boss, "Link two")
    here, elsewhere = vendor(boss, "Here"), vendor(boss, "Elsewhere")
    serve(boss, here, ceremony)
    serve(boss, elsewhere, other)
    item = add_item(admin, ceremony, vendor_id=here["id"])
    assert item["vendor_id"] == here["id"]

    for wrong in (elsewhere["id"], "nonsense", "00000000-0000-0000-0000-000000000000", 7):
        for refused in (
            admin.post(f"/api/ceremonies/{ceremony}/headcount-items", json={"name": "L", "kind": "meals", "vendor_id": wrong}),
            admin.patch(f"/api/headcount-items/{item['id']}", json={"vendor_id": wrong}),
        ):
            assert refused.status_code == 422, wrong
            assert refused.json() == {"error": "invalid_request", "fields": {"vendor_id": "not_serving"}}
    assert items(admin, ceremony) == [item]

    unlinked = admin.patch(f"/api/headcount-items/{item['id']}", json={"vendor_id": None})
    assert unlinked.status_code == 200 and unlinked.json()["vendor_id"] is None


def test_a_ceremony_with_linked_items_cannot_be_taken_from_a_vendor(boss, admin):
    ceremony = new_ceremony(boss)
    made = vendor(boss)
    serve(boss, made, ceremony)
    item = add_item(admin, ceremony, vendor_id=made["id"])

    refused = boss.put(f"/api/vendors/{made['id']}/ceremonies", json={"ceremony_ids": []})
    assert refused.status_code == 409 and refused.json() == {"error": "linked_items"}
    assert boss.get(f"/api/vendors/{made['id']}").json()["ceremony_ids"] == [ceremony]

    assert admin.delete(f"/api/headcount-items/{item['id']}").status_code == 204  # a removed Item holds nothing
    assert serve(boss, made)["ceremony_ids"] == []


def test_the_sheet_has_only_finalized_numbers_and_no_names_sides_or_health_data(boss, admin, counted):
    ceremony = counted["ceremony"]
    made = vendor(boss)
    serve(boss, made, ceremony)
    lunch = add_item(admin, ceremony, vendor_id=made["id"])
    chairs = add_item(admin, ceremony, name="Chairs", kind="seats", vendor_id=made["id"])
    add_item(admin, ceremony, name="Not theirs", kind="other")
    final = saved(admin, lunch, 8, finalize=True)
    saved(admin, chairs, 41, {**split(), "plates": None})  # a draft only
    guest = counted["guests"]["C1"]
    noted = boss.put(
        f"/api/guests/{guest}/health-note",
        json={"conditions": ["diabetic", "other"], "note": MARKER,
              "consent": {"given_by_guest_id": guest, "as": "self", "wording_version": WORDING_VERSION}},
    )
    assert noted.status_code == 204, noted.text

    lines = []
    with logs.watch(lines.append):
        answered = sheet(admin, made, ceremony)
        downloaded = sheet(admin, made, ceremony, format="csv")
    assert answered.status_code == 200, answered.text
    found = answered.json()
    assert found["vendor"] == {"id": made["id"], "name": "Sheet Kitchen", "kind": "caterer"}
    assert (found["ceremony"]["id"], found["ceremony"]["name"]) == (ceremony, "Count lunch")
    assert found["items"] == [  # oldest first; made in the same instant here, so by name
        {"item_id": chairs["id"], "name": "Chairs", "kind": "seats", "finalized": False, "number": None,
         "split": None, "finalized_at": None},
        {"item_id": lunch["id"], "name": "Lunch", "kind": "meals", "finalized": True, "number": 8,
         "split": split(), "finalized_at": final["finalized_at"]},
    ]

    chairs_row, lunch_row = sheet_rows(admin, made, ceremony)
    assert (lunch_row["Item"], lunch_row["Number"], lunch_row["Jain"], lunch_row["No sugar"], lunch_row["Adult plates"],
            lunch_row["Infants (no plate)"]) == ("Lunch", "8", "1", "2", "6", "1")
    assert lunch_row["Finalized at (IST)"]
    assert (chairs_row["Number"], chairs_row["Veg"], chairs_row["Finalized at (IST)"]) == ("not final yet", "", "")

    names = [f"Count {key}" for key in HOUSEHOLDS] + [f"Count {m[0]}" for members in HOUSEHOLDS.values() for m in members]
    for text in (answered.text, downloaded.text, json.dumps(lines)):
        for secret in (*names, MARKER, "diabetic", "by_side", "Bride", "Groom", "Not theirs"):
            assert secret not in text, secret
    assert "Sheet Kitchen" not in json.dumps(lines) and "Lunch" not in json.dumps(lines)


@pytest.mark.parametrize("start", ["=", "+", "-", "@"])
def test_the_csv_never_starts_a_cell_with_a_formula(boss, admin, start):
    ceremony = new_ceremony(boss, f"{start}SUM(C1)")
    made = vendor(boss, f"{start}HYPERLINK(1)")
    serve(boss, made, ceremony)
    add_item(admin, ceremony, name=f"{start}cmd|' /C calc'!A0", vendor_id=made["id"])

    [row] = sheet_rows(admin, made, ceremony)
    assert row["Item"] == f"'{start}cmd|' /C calc'!A0"
    assert row["Vendor"] == f"'{start}HYPERLINK(1)"
    assert row["Ceremony"] == f"'{start}SUM(C1)"


def test_unknown_or_not_serving_is_not_found_and_bad_bodies_are_refused(boss, admin):
    ceremony = new_ceremony(boss)
    made = vendor(boss)
    nowhere = "00000000-0000-0000-0000-000000000000"
    for answer_ in (
        sheet(admin, made, ceremony),  # doesn't serve it
        sheet(admin, {"id": nowhere}, ceremony),
        sheet(admin, made, nowhere),
        admin.get(f"/api/vendors/{made['id']}/sheet"),
        boss.put(f"/api/vendors/{nowhere}/ceremonies", json={"ceremony_ids": []}),
    ):
        assert answer_.status_code == 404 and answer_.json() == {"error": "not_found"}
    for body in (None, {}, {"ceremony_ids": "x"}, {"ceremony_ids": [nowhere]}, {"ceremony_ids": [1]}, {"ceremony_ids": [], "x": 1}):
        refused = boss.put(f"/api/vendors/{made['id']}/ceremonies", json=body)
        assert refused.status_code == 422, body
    assert sheet(admin, made, ceremony, format="pdf").status_code == 422


@pytest.mark.parametrize("who", ["inviter-1", "coordinator-1", None])
def test_refusals_per_route(make_client, boss, who):
    ceremony = new_ceremony(boss)
    made = vendor(boss)
    serve(boss, made, ceremony)
    person = make_client() if who is None else signed_in(make_client, who)
    for answer_ in (
        person.put(f"/api/vendors/{made['id']}/ceremonies", json={"ceremony_ids": []}),
        sheet(person, made, ceremony),
        sheet(person, made, ceremony, format="csv"),
    ):
        assert answer_.status_code == (401 if who is None else 403)
        assert "Sheet Kitchen" not in answer_.text
    assert boss.get(f"/api/vendors/{made['id']}").json()["ceremony_ids"] == [ceremony]


def test_manage_headcounts_alone_cannot_change_a_vendors_ceremonies(boss, admin):
    ceremony = new_ceremony(boss)
    made = vendor(boss)
    assert admin.put(f"/api/vendors/{made['id']}/ceremonies", json={"ceremony_ids": [ceremony]}).status_code == 403


def test_log_lines_for_the_new_routes_carry_ids_and_counts_only(boss, admin):
    ceremony = new_ceremony(boss, MARKER)
    made = vendor(boss, f"{MARKER}-vendor")
    lines = []
    with logs.watch(lines.append):
        serve(boss, made, ceremony)
        add_item(admin, ceremony, name=f"{MARKER}-item", vendor_id=made["id"])
        assert sheet(admin, made, ceremony).status_code == 200
    text = json.dumps(lines)
    assert MARKER not in text
    assert made["id"] in text and ceremony in text


# ---- linking while the Vendor's Ceremonies change ------------------------------------------------


def while_another_holds(dev_db, engine, first, request):
    """`request()` sent while `first(conn)` is done but not committed; committed once the request waits."""
    with ThreadPoolExecutor(1) as pool:
        with engine.begin() as conn:
            first(conn)
            pending = pool.submit(request)
            for _ in range(200):
                if pending.done() or query(dev_db, "SELECT 1 FROM pg_locks WHERE NOT granted"):
                    break
                time.sleep(0.05)
        return pending.result(timeout=30)


@pytest.mark.parametrize("how", ["add", "edit"])
def test_linking_a_vendor_as_it_stops_serving_is_refused_not_an_error(boss, admin, dev_db, how):
    ceremony = new_ceremony(boss)
    made = vendor(boss)
    serve(boss, made, ceremony)
    item = add_item(admin, ceremony)
    take_away = lambda conn: vendors.set_ceremonies(conn, made["id"], {"ceremony_ids": []}, None)  # noqa: E731
    link = {
        "add": lambda: admin.post(
            f"/api/ceremonies/{ceremony}/headcount-items", json={"name": "L", "kind": "meals", "vendor_id": made["id"]}
        ),
        "edit": lambda: admin.patch(f"/api/headcount-items/{item['id']}", json={"vendor_id": made["id"]}),
    }[how]

    refused = while_another_holds(dev_db, admin.app.state.engine, take_away, link)

    assert refused.status_code == 422, refused.text
    assert refused.json() == {"error": "invalid_request", "fields": {"vendor_id": "not_serving"}}


def test_taking_a_ceremony_away_as_an_item_links_is_refused_not_an_error(boss, admin, dev_db):
    ceremony = new_ceremony(boss)
    made = vendor(boss)
    serve(boss, made, ceremony)
    by = uuid.UUID(str(staff_id("admin-1")))
    link = lambda conn: headcounts.add_item(  # noqa: E731
        conn, uuid.UUID(ceremony), {"name": "L", "kind": "meals", "vendor_id": made["id"]}, by, datetime.now(UTC)
    )

    refused = while_another_holds(
        dev_db, admin.app.state.engine, link,
        lambda: boss.put(f"/api/vendors/{made['id']}/ceremonies", json={"ceremony_ids": []}),
    )

    assert refused.status_code == 409 and refused.json() == {"error": "linked_items"}, refused.text
