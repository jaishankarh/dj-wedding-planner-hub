"""Headcount Items and the Proposed Headcount (Spec 6c.1, #300), through the HTTP API against a real
PostgreSQL with the seed wedding. admin-1 is an Admin, so holds Manage Headcounts by Role default."""

import inspect
import json
import uuid

import pytest

from conftest import query
from staff_harness import accept_notice, client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import headcounts, headcounts_routes, logs
from wedding_api.health_notes import WORDING_VERSION
from wedding_api.seed_data import staff_id


MARKER = "zz-headcount-marker-41c7"


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def admin(make_client):
    return signed_in(make_client, "admin-1")


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def new_ceremony(boss, name="Count lunch"):
    made = boss.post("/api/ceremonies", json={"name": name, "kind": "marriage"})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def add_item(who, ceremony, **body):
    made = who.post(f"/api/ceremonies/{ceremony}/headcount-items", json={"name": "Lunch", "kind": "meals", **body})
    assert made.status_code == 201, made.text
    return made.json()


def items(who, ceremony):
    answer = who.get(f"/api/ceremonies/{ceremony}/headcount-items")
    assert answer.status_code == 200, answer.text
    return answer.json()["items"]


def test_an_admin_adds_items_to_a_ceremony_and_lists_them(admin, boss):
    ceremony = new_ceremony(boss)
    lunch = add_item(admin, ceremony, name="  Muhurtham lunch ")
    gifts = add_item(admin, ceremony, name="Return gifts", kind="return_gifts", include_infants=True)

    assert lunch == {"id": lunch["id"], "ceremony_id": ceremony, "name": "Muhurtham lunch", "kind": "meals", "include_infants": False, "vendor_id": None}
    assert gifts["include_infants"] is True
    assert items(admin, ceremony) == [lunch, gifts]


# ---- the proposal, against a hand count ------------------------------------------------------------

# 12 invited: 6 attending, 2 declined, 4 unanswered; a thirteenth Guest is Excluded.
# (key, Side, age, Diet, Food Needs, answer)
YES, NO = "attending", "not_attending"
HOUSEHOLDS = {
    "A": [
        ("A1", "bride", 40, "jain", ["no_sugar"], YES),
        ("A2", "bride", 38, "veg", [], YES),
        ("A3", "bride", 15, "non_veg", [], YES),  # a Teen
        ("A4", "bride", 7, "veg", ["low_salt"], YES),  # a Child
    ],
    "B": [
        ("B1", "groom", 50, "non_veg", [], YES),
        ("B2", "groom", 1, None, [], YES),  # an Infant
        ("B3", "groom", 45, "veg", [], NO),
        ("B4", "groom", 70, "jain", [], NO),
    ],
    "C": [
        ("C1", "groom", 33, None, [], None),  # Diet not answered: counted as Veg
        ("C2", "groom", 31, "non_veg", [], None),
        ("C3", "bride", 29, "jain", [], None),
        ("C4", "groom", 62, "veg", ["no_sugar"], None),
        ("C5", "groom", 25, "non_veg", [], None),  # Excluded
    ],
}


def make_household(boss, key, members):
    guests = [
        {"name": f"Count {m[0]}", "side": m[1], "stated_age": m[2], "diet": m[3], "food_needs": m[4]} for m in members
    ]
    made = boss.post("/api/households", json={"name": f"Count {key}", "default_side": "bride", "guests": guests})
    assert made.status_code == 201, made.text
    household = made.json()
    by_name = {g["name"]: g["id"] for g in household["guests"]}
    return household["id"], {m[0]: by_name[f"Count {m[0]}"] for m in members}


def answer(client_, household, ceremony, answers):
    """Answer on the Household Link, as the Household would."""
    token = client_.app.state.links.reissue(household=uuid.UUID(household))
    accept_notice(client_, token)
    sent = client_.put(
        "/api/link/rsvp/attendance",
        headers={"X-Link-Token": token},
        json={"answers": [{"guest_id": g, "ceremony_id": ceremony, "answer": a} for g, a in answers]},
    )
    assert sent.status_code == 200, sent.text


@pytest.fixture
def counted(boss):
    ceremony = new_ceremony(boss)
    households, guests = {}, {}
    for key, members in HOUSEHOLDS.items():
        households[key], ids = make_household(boss, key, members)
        guests.update(ids)
        invited = boss.post(f"/api/households/{households[key]}/invitations", json={"ceremony_id": ceremony})
        assert invited.status_code == 201, invited.text
    excluded = boss.post(
        f"/api/households/{households['C']}/invitations/{ceremony}/exclusions", json={"guest_id": guests["C5"]}
    )
    assert excluded.status_code == 201, excluded.text
    for key, members in HOUSEHOLDS.items():
        given = [(guests[m[0]], m[5]) for m in members if m[5]]
        if given:
            answer(boss, households[key], ceremony, given)
    return {"ceremony": ceremony, "households": households, "guests": guests}


def proposal(who, item):
    answered = who.get(f"/api/headcount-items/{item['id']}/proposal")
    assert answered.status_code == 200, answered.text
    return answered.json()


def cell(confirmed, expected, maximum):
    return {"confirmed": confirmed, "expected": expected, "maximum": maximum}


def test_a_meals_proposal_matches_the_hand_count(admin, counted):
    item = add_item(admin, counted["ceremony"])

    # Meals counts plates: the Infant gets none, and is shown as its own count. The four unanswered
    # Guests (Household C, no home city, no other Ceremony) each add 35%: 1.4, so 2, shared out by largest
    # remainder among the Diets (Veg .7, Non-veg .35, Jain .35) and the Sides (Bride .35, Groom 1.05).
    assert proposal(admin, item) == {
        "item": item,
        "confirmed": 5,
        "expected": 7,
        "maximum": 9,
        "by_diet": {"veg": cell(2, 3, 4), "non_veg": cell(2, 3, 3), "jain": cell(1, 1, 2)},
        "by_food_need": {"no_sugar": cell(1, 2, 2), "low_salt": cell(1, 1, 1), "satvik": cell(0, 0, 0), "vegan": cell(0, 0, 0)},
        "by_side": {"bride": cell(4, 5, 5), "groom": cell(1, 2, 4)},
        "plates": {"adult": cell(4, 6, 8), "child": cell(1, 1, 1), "infant": cell(1, 1, 1)},
        "explanation": {
            "added": 2,
            "unanswered": 4,
            "groups": [
                {"rule": "out_of_town_silent", "households": 1, "guests": 4, "rate": 35, "blended_households": 0, "likely": 1.4},
            ],
        },
        "ai": {"number": 7, "explanation": "Stand-in suggestion: 5 attending, plus about half of the 4 not yet answered."},
    }


def test_other_kinds_leave_infants_out_unless_the_item_includes_them(admin, counted):
    seats = proposal(admin, add_item(admin, counted["ceremony"], name="Chairs", kind="seats"))
    assert (seats["confirmed"], seats["expected"], seats["maximum"], seats["plates"]) == (5, 7, 9, None)
    assert seats["by_side"]["groom"] == cell(1, 2, 4)

    gifts = proposal(admin, add_item(admin, counted["ceremony"], name="Gifts", kind="return_gifts", include_infants=True))
    assert (gifts["confirmed"], gifts["expected"], gifts["maximum"], gifts["plates"]) == (6, 8, 10, None)
    assert gifts["by_side"]["groom"] == cell(2, 3, 5)
    assert gifts["by_diet"]["veg"] == cell(3, 4, 5)  # the Infant's Diet is not answered: Veg


# ---- Expected: the baseline's facts and rates ------------------------------------------------------


def test_the_baseline_reads_other_ceremonies_home_city_and_turnout(admin, boss):
    ceremony, other = new_ceremony(boss), new_ceremony(boss, "Count sangeet")
    city = next(c["city"] for c in boss.get("/api/ceremonies").json()["ceremonies"] if c["id"] == ceremony)

    def household(key, home_city=None, *, invited_to=(ceremony,)):
        made, ids = make_household(boss, key, [(f"{key}1", "bride", 30, None, [])])
        if home_city:
            assert boss.patch(f"/api/households/{made}", json={"home_city": home_city}).status_code == 200
        for where in invited_to:
            assert boss.post(f"/api/households/{made}/invitations", json={"ceremony_id": where}).status_code == 201
        return made, ids[f"{key}1"]

    elsewhere, guest = household("E", invited_to=(ceremony, other))
    answer(boss, elsewhere, other, [(guest, YES)])
    household("L", city.upper())
    household("T", "Elsewhere City")
    item = add_item(admin, ceremony, name="Chairs", kind="seats")

    groups = {g["rule"]: (g["households"], g["likely"]) for g in proposal(admin, item)["explanation"]["groups"]}
    assert groups == {"answered_elsewhere": (1, 0.9), "local_silent": (1, 0.6), "out_of_town_silent": (1, 0.3)}

    # Five answered Households of the same Side and Proposer: turnout (all attending) blends in.
    for n in range(5):
        made, guest = household(f"R{n}")
        answer(boss, made, ceremony, [(guest, YES)])
    found = proposal(admin, item)
    assert (found["confirmed"], found["expected"]) == (5, 8)  # (0.9 + 0.6 + 0.35 + 3) / 2 = 2.425, so 3
    assert [g["blended_households"] for g in found["explanation"]["groups"]] == [1, 1, 1]


def rates(who):
    answered = who.get("/api/settings/headcounts")
    assert answered.status_code == 200, answered.text
    return answered.json()


DEFAULT_RATES = {"answered_elsewhere": 90, "local_silent": 60, "out_of_town_silent": 35, "ai_fallback": False}


def test_changing_a_rate_changes_expected_and_is_in_the_settings_history(admin, boss, counted):
    item = add_item(admin, counted["ceremony"])
    assert rates(admin) == DEFAULT_RATES

    changed = admin.put("/api/settings/headcounts", json={"out_of_town_silent": 100, "local_silent": 60})
    assert changed.status_code == 200, changed.text
    assert changed.json() == rates(admin) == {**DEFAULT_RATES, "out_of_town_silent": 100}
    assert proposal(admin, item)["expected"] == 9

    [only] = boss.get("/api/settings/history", params={"setting": "rate_out_of_town_silent"}).json()["changes"]
    assert (only["old"], only["new"], only["setting_label"]) == (35, 100, "Headcount rate: out of town, no answer")
    assert boss.get("/api/settings/history", params={"setting": "rate_local_silent"}).json()["changes"] == []


@pytest.mark.parametrize(
    "body, fields",
    [
        ({"local_silent": 101}, {"local_silent": "invalid"}),
        ({"local_silent": -1}, {"local_silent": "invalid"}),
        ({"local_silent": "50"}, {"local_silent": "invalid"}),
        ({"local_silent": True}, {"local_silent": "invalid"}),
        ({"answered_elsewhere": 80, "local_silent": 0.5}, {"local_silent": "invalid"}),
        ({"turnout": 50}, {"turnout": "unknown"}),
        ({}, None),
    ],
)
def test_a_wrong_rate_changes_nothing(admin, body, fields):
    refused = admin.put("/api/settings/headcounts", json=body)
    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_request", **({"fields": fields} if fields else {})}
    assert rates(admin) == DEFAULT_RATES


@pytest.mark.parametrize("who", ["inviter-1", "coordinator-1", None])
def test_only_manage_headcounts_reads_or_changes_the_rates(make_client, admin, who):
    person = make_client() if who is None else signed_in(make_client, who)
    for answer_ in (person.get("/api/settings/headcounts"), person.put("/api/settings/headcounts", json={"local_silent": 1})):
        assert answer_.status_code == (401 if who is None else 403)
    assert rates(admin) == DEFAULT_RATES


def test_items_can_be_renamed_and_removed(admin, boss):
    ceremony = new_ceremony(boss)
    item = add_item(admin, ceremony, name="Chairs", kind="seats")

    renamed = admin.patch(f"/api/headcount-items/{item['id']}", json={"name": " Seats ", "include_infants": True})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json() == {**item, "name": "Seats", "include_infants": True}
    assert items(admin, ceremony) == [renamed.json()]

    removed = admin.delete(f"/api/headcount-items/{item['id']}")
    assert removed.status_code == 204
    assert items(admin, ceremony) == []
    gone = f"/api/headcount-items/{item['id']}"
    for answer_ in (admin.get(f"{gone}/proposal"), admin.patch(gone, json={"name": "Back"}), admin.delete(gone)):
        assert answer_.status_code == 404 and answer_.json() == {"error": "not_found"}


@pytest.mark.parametrize(
    "body, fields",
    [
        ({"name": "  ", "kind": "meals"}, {"name": "invalid"}),
        ({"name": "x" * 81, "kind": "other"}, {"name": "invalid"}),
        ({"name": "Lunch", "kind": "buses"}, {"kind": "unknown"}),
        ({"name": "Lunch", "kind": "meals", "include_infants": True}, {"include_infants": "not_for_meals"}),
        ({"name": "Lunch", "kind": "seats", "include_infants": "yes"}, {"include_infants": "invalid"}),
        (None, {"name": "invalid", "kind": "unknown"}),
    ],
)
def test_a_wrong_item_names_the_field(admin, boss, body, fields):
    ceremony = new_ceremony(boss)
    refused = admin.post(f"/api/ceremonies/{ceremony}/headcount-items", json=body)
    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_request", "fields": fields}
    assert items(admin, ceremony) == []


def test_an_edit_cannot_change_the_kind_or_break_a_rule(admin, boss):
    ceremony = new_ceremony(boss)
    lunch = add_item(admin, ceremony)
    for body in ({"kind": "seats"}, {"include_infants": True}, {"name": ""}, {}):
        refused = admin.patch(f"/api/headcount-items/{lunch['id']}", json=body)
        assert refused.status_code == 422, body
    assert items(admin, ceremony) == [lunch]


def test_unknown_ids_are_not_found(admin):
    nowhere = "00000000-0000-0000-0000-000000000000"
    for answer_ in (
        admin.get(f"/api/ceremonies/{nowhere}/headcount-items"),
        admin.post("/api/ceremonies/nonsense/headcount-items", json={"name": "Lunch", "kind": "meals"}),
        admin.get(f"/api/headcount-items/{nowhere}/proposal"),
        admin.get("/api/headcount-items/nonsense/proposal"),
    ):
        assert answer_.status_code == 404 and answer_.json() == {"error": "not_found"}


# ---- who never counts ------------------------------------------------------------------------------


def test_proposed_and_removed_households_never_count(admin, boss, counted, dev_db):
    item = add_item(admin, counted["ceremony"])
    removed = boss.post(f"/api/households/{counted['households']['A']}/remove", json={})
    assert removed.status_code in (200, 204), removed.text
    after_removal = proposal(admin, item)
    assert (after_removal["confirmed"], after_removal["maximum"]) == (1, 5)

    # No route invites a Proposed Household, so this state is written directly (as the resolver tests do).
    query(dev_db, f"UPDATE households SET planning_status = 'proposed', proposer_id = NULL WHERE id = '{counted['households']['C']}'")
    after_proposed = proposal(admin, item)
    assert (after_proposed["confirmed"], after_proposed["maximum"]) == (1, 1)


def test_a_health_note_changes_no_number_and_is_in_no_response(admin, boss, counted):
    item = add_item(admin, counted["ceremony"])
    before = proposal(admin, item)
    guest = counted["guests"]["C1"]
    noted = boss.put(
        f"/api/guests/{guest}/health-note",
        json={"conditions": ["diabetic", "other"], "note": MARKER,
              "consent": {"given_by_guest_id": guest, "as": "self", "wording_version": WORDING_VERSION}},
    )
    assert noted.status_code == 204, noted.text

    lines = []
    with logs.watch(lines.append):
        answers = [
            admin.get(f"/api/headcount-items/{item['id']}/proposal"),
            admin.get(f"/api/ceremonies/{counted['ceremony']}/headcount-items"),
        ]
    assert answers[0].json() == before
    for answer_ in answers:
        assert MARKER not in answer_.text and "diabetic" not in answer_.text
    assert MARKER not in json.dumps(lines) and "diabetic" not in json.dumps(lines)


def test_the_headcount_module_never_imports_health_notes():
    for module in (headcounts, headcounts_routes):
        assert "health_notes" not in {name for name in vars(module)}
        assert "import health_notes" not in inspect.getsource(module)
        assert "from .health_notes" not in inspect.getsource(module)


# ---- access ----------------------------------------------------------------------------------------


def routes(ceremony, item):
    return [
        ("GET", f"/api/ceremonies/{ceremony}/headcount-items", None),
        ("POST", f"/api/ceremonies/{ceremony}/headcount-items", {"name": "Sneaky", "kind": "other"}),
        ("PATCH", f"/api/headcount-items/{item}", {"name": "Sneaky"}),
        ("DELETE", f"/api/headcount-items/{item}", None),
        ("GET", f"/api/headcount-items/{item}/proposal", None),
    ]


@pytest.mark.parametrize("who", ["inviter-1", "coordinator-1", None])
def test_inviters_coordinators_and_signed_out_callers_are_refused_on_every_route(make_client, admin, boss, who):
    ceremony = new_ceremony(boss)
    item = add_item(admin, ceremony)
    person = make_client() if who is None else signed_in(make_client, who)
    for method, path, body in routes(ceremony, item["id"]):
        refused = person.request(method, path, json=body)
        assert refused.status_code == (401 if who is None else 403), (method, path)
        assert "Lunch" not in refused.text
    assert items(admin, ceremony) == [item]


def test_the_super_admin_can_grant_manage_headcounts(make_client, boss):
    ceremony = new_ceremony(boss)
    inviter = signed_in(make_client, "inviter-1")
    granted = boss.post(f"/api/access/people/{staff_id('inviter-1')}/grants", json={"permission": "manage_headcounts"})
    assert granted.status_code in (200, 201), granted.text
    assert items(inviter, ceremony) == []


def test_log_lines_carry_ids_and_counts_only(admin, counted):
    lines = []
    with logs.watch(lines.append):
        item = add_item(admin, counted["ceremony"], name="Secret thali")
        admin.patch(f"/api/headcount-items/{item['id']}", json={"name": "Hidden thali"})
        proposal(admin, item)
        admin.delete(f"/api/headcount-items/{item['id']}")
        admin.put("/api/settings/headcounts", json={"local_silent": 50})
    said = [line for line in lines if line["event"].startswith("headcount") and line["event"] != "headcount estimate"]
    assert [line["event"] for line in said] == [
        "headcount item added", "headcount item edited", "headcount proposed", "headcount item removed",
        "headcount rates changed",
    ]
    assert all(line["headcount_item"] == item["id"] and line["ceremony"] == counted["ceremony"] for line in said[:-1])
    assert "thali" not in json.dumps(lines) and "Count A1" not in json.dumps(lines)
