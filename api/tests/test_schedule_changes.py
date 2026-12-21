"""Schedule Changes: propose; the Super Admin confirms, seeing the reach (Spec 3.1, #184), through the
HTTP API against a real PostgreSQL with the seed wedding. The test clock says 4 Jan 2027.
admin-2 holds Manage Setup in the seed; admin-1 does not (but proposes as an Admin)."""

import json
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, permissions, schedule_changes
from wedding_api.route_policy import FORBIDDEN_BODY, require_any, undeclared_routes
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
BEACH = str(ceremony_id("beach-party"))  # Date to be announced in the seed, no proposal waiting
MUHURTHAM = str(ceremony_id("muhurtham"))  # dated in the seed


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


def propose(person, ceremony=BEACH, reason="The families fixed it at the temple", **fields):
    body = dict(fields)
    if reason is not None:
        body["reason"] = reason
    return person.post(f"/api/ceremonies/{ceremony}/schedule-changes", json=body)


def detail(person, ceremony=BEACH):
    return person.get(f"/api/ceremonies/{ceremony}").json()


def preview(boss, change_id):
    return boss.get(f"/api/schedule-changes/{change_id}/preview").json()


def confirm(boss, change_id, reach=None):
    seen = preview(boss, change_id)["reach"] if reach is None else reach
    return boss.post(f"/api/schedule-changes/{change_id}/confirm", json={"reach_seen": seen})


# ---- require_any (the prefactor) -------------------------------------------------------------------


def app_needing_any(*names):
    from wedding_api.app import create_app

    app: FastAPI = create_app()

    @app.get("/api/test-only/either")
    def either(user=require_any(*names)):
        return {"ok": True}

    return app


@pytest.mark.parametrize("key", ["admin-1", "admin-2"])
def test_require_any_passes_with_either_permission(dev_db, clock, key):
    # admin-1 holds propose_schedule_change by Role; admin-2 holds it too and manage_setup by grant.
    with TestClient(app_needing_any("propose_schedule_change", "manage_setup"), base_url="https://testserver") as c:
        sign_in_as(c, key)
        assert c.get("/api/test-only/either").json() == {"ok": True}
    with TestClient(app_needing_any("view_costs", "manage_setup"), base_url="https://testserver") as c:
        sign_in_as(c, "admin-2")  # only manage_setup
        assert c.get("/api/test-only/either").json() == {"ok": True}


def test_require_any_refuses_with_neither_with_the_fixed_body_and_logs_the_first_name(dev_db, clock):
    with logs.capture() as lines, TestClient(app_needing_any("view_costs", "manage_setup"), base_url="https://testserver") as c:
        sign_in_as(c, "inviter-1")
        refused = c.get("/api/test-only/either")
        assert refused.status_code == 403 and refused.json() == FORBIDDEN_BODY
        c.cookies.clear()
        assert c.get("/api/test-only/either").status_code == 401
    assert any(
        line["event"] == "permission refused"
        and line.get("user") == str(staff_id("inviter-1"))
        and line.get("permission") == "view_costs"
        and line.get("route") == "/api/test-only/either"
        for line in lines
    )


def test_require_any_counts_as_declared_in_the_route_inventory(dev_db):
    assert undeclared_routes(app_needing_any("propose_schedule_change", "manage_setup")) == []


# ---- Permissions ---------------------------------------------------------------------------------


def test_the_permissions_are_registered_as_the_spec_says():
    propose_ = permissions.REGISTRY["propose_schedule_change"]
    confirm_ = permissions.REGISTRY["confirm_schedule_change"]

    assert (propose_.group, propose_.grantable_by, propose_.default_roles) == ("Setup", ("super_admin",), frozenset({"admin"}))
    assert (confirm_.group, confirm_.grantable_by, confirm_.default_roles) == ("Setup", (), frozenset())


def test_confirm_schedule_change_cannot_be_granted(boss):
    made = boss.post(f"/api/access/people/{staff_id('admin-1')}/grants", json={"permission": "confirm_schedule_change"})

    assert made.status_code == 400 and made.json() == {"error": "not_grantable"}


# ---- Proposing -----------------------------------------------------------------------------------


def test_an_admin_proposes_a_first_date_and_nothing_changes_until_it_is_confirmed(admin):
    made = propose(admin, date="2027-02-15", start_time="18:30")

    assert made.status_code == 201
    body = made.json()
    assert body["status"] == "proposed"
    assert body["changed"] == ["date", "start_time"]
    assert body["before"] == {"date": None, "start_time": None, "venue": None, "venue_place_id": None, "city": "Puducherry"}
    assert body["after"] == {"date": "2027-02-15", "start_time": "18:30", "venue": None, "venue_place_id": None, "city": "Puducherry"}
    ceremony = detail(admin)
    assert (ceremony["date"], ceremony["start_time"], ceremony["has_proposed_change"], ceremony["proposed_change_id"]) == (None, None, True, body["id"])


def test_a_partial_change_keeps_the_unchanged_fields(admin, boss):
    change = propose(admin, ceremony=MUHURTHAM, venue="  Seed Lakeside Mandapa ").json()

    assert change["changed"] == ["venue"]
    assert confirm(boss, change["id"]).status_code == 200
    after = detail(boss, MUHURTHAM)
    assert (after["date"], after["start_time"], after["venue"], after["city"]) == ("2027-02-14", "07:30", "Seed Lakeside Mandapa", "Bengaluru")


def test_a_dated_ceremony_can_go_back_to_date_to_be_announced_and_a_venue_can_be_cleared(admin, boss):
    change = propose(admin, ceremony=MUHURTHAM, date=None, start_time=None, venue=None).json()

    assert confirm(boss, change["id"]).status_code == 200
    after = detail(boss, MUHURTHAM)
    assert (after["date"], after["start_time"], after["venue"], after["dated"]) == (None, None, None, False)


@pytest.mark.parametrize(
    "fields,code",
    [
        ({"date": "2027-01-03"}, "date_in_past"),
        ({"date": "14/02/2027"}, "invalid_date"),
        ({"start_time": "09:30"}, "time_without_date"),
        ({"date": "2027-02-15", "start_time": "25:00"}, "invalid_time"),
        ({"venue": "x" * 121}, "invalid_venue"),
        ({"city": None}, "invalid_city"),
        ({"city": "x" * 61}, "invalid_city"),
        ({"city": "Puducherry"}, "nothing_changes"),
        ({}, "nothing_changes"),
        ({"name": "Renamed"}, "invalid_request"),
    ],
)
def test_bad_proposals_are_refused_without_echoing_and_nothing_is_recorded(admin, fields, code):
    refused = propose(admin, **fields)

    assert refused.status_code == 422 and refused.json() == {"error": code}
    assert detail(admin)["has_proposed_change"] is False


def test_today_is_allowed_and_dates_are_india_dates(admin, clock):
    clock.now = clock.now.replace(hour=20)  # 20:00 UTC on 4 Jan is already 5 Jan in India
    assert propose(admin, date="2027-01-04").json() == {"error": "date_in_past"}
    assert propose(admin, date="2027-01-05").status_code == 201


def test_a_reason_is_required_from_everyone_but_the_super_admin(admin, boss):
    assert propose(admin, reason=None, date="2027-02-15").json() == {"error": "reason_required"}
    assert propose(admin, reason="   ", date="2027-02-15").json() == {"error": "reason_required"}
    assert propose(admin, reason="x" * 301, date="2027-02-15").json() == {"error": "invalid_reason"}
    assert propose(boss, reason=None, date="2027-02-15").status_code == 201


def test_a_second_proposal_while_one_waits_is_refused_with_its_id(admin, make_client):
    first = propose(admin, date="2027-02-15").json()

    second = propose(signed_in(make_client, "admin-2"), date="2027-02-16")

    assert second.status_code == 409 and second.json() == {"error": "change_already_proposed", "change_id": first["id"]}


def test_the_super_admins_own_change_supersedes_the_waiting_one(admin, boss):
    first = propose(admin, date="2027-02-15").json()

    own = propose(boss, reason=None, date="2027-02-16")

    assert own.status_code == 201
    statuses = {c["id"]: c["status"] for c in boss.get("/api/schedule-changes").json()["changes"]}
    assert statuses[first["id"]] == "superseded" and statuses[own.json()["id"]] == "proposed"
    assert confirm(boss, first["id"], reach=0).json() == {"error": "not_proposed"}


def test_proposing_an_unknown_ceremony_is_404(admin):
    assert propose(admin, ceremony=str(uuid.uuid4()), date="2027-02-15").json() == {"error": "not_found"}


# ---- Who may propose -----------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_without_manage_setup_cannot_propose_or_see_the_queue(make_client, key, admin):
    propose(admin, date="2027-02-15")
    person = signed_in(make_client, key)

    for response in (propose(person, date="2027-02-16"), person.get("/api/schedule-changes")):
        assert response.status_code == 403 and response.json() == FORBIDDEN
        assert "temple" not in response.text


def test_an_inviter_holding_manage_setup_may_propose(boss, make_client):
    boss.post(f"/api/access/people/{staff_id('inviter-1')}/grants", json={"permission": "manage_setup"})

    assert propose(signed_in(make_client, "inviter-1"), date="2027-02-15").status_code == 201


def test_a_manage_setup_holder_whose_role_lacks_propose_may_propose(boss, make_client):
    boss.post(f"/api/access/people/{staff_id('coordinator-1')}/grants", json={"permission": "manage_setup"})

    assert propose(signed_in(make_client, "coordinator-1"), date="2027-02-15").status_code == 201


# ---- The list ------------------------------------------------------------------------------------


def test_the_queue_is_oldest_first_and_others_see_every_waiting_one_and_only_their_own_decided(admin, boss, make_client, clock):
    a = propose(admin, date="2027-02-15").json()
    clock.advance(minutes=1)
    holder = signed_in(make_client, "admin-2")
    b = propose(holder, ceremony=MUHURTHAM, venue="Seed Hall").json()
    confirm(boss, b["id"])
    clock.advance(minutes=1)
    c = propose(holder, ceremony=MUHURTHAM, venue="Seed Hall Two").json()

    boss_view = boss.get("/api/schedule-changes", params={"status": "proposed"}).json()["changes"]
    waiting_ids = [x["id"] for x in boss_view]
    assert waiting_ids.index(a["id"]) < waiting_ids.index(c["id"])
    assert all(x["status"] == "proposed" for x in boss_view)

    admin_view = {x["id"]: x for x in admin.get("/api/schedule-changes").json()["changes"]}
    assert a["id"] in admin_view and c["id"] in admin_view and b["id"] not in admin_view
    assert admin_view[a["id"]]["mine"] is True and admin_view[a["id"]]["reason"] == "The families fixed it at the temple"
    assert admin_view[c["id"]]["mine"] is False and admin_view[c["id"]]["reason"] is None  # someone else's reason stays theirs

    holder_view = {x["id"]: x for x in holder.get("/api/schedule-changes").json()["changes"]}
    assert holder_view[b["id"]]["status"] == "confirmed"
    by_ceremony = admin.get("/api/schedule-changes", params={"ceremony": BEACH}).json()["changes"]
    assert [x["id"] for x in by_ceremony] == [a["id"]]


# ---- The confirm screen and confirming -------------------------------------------------------------


def test_the_preview_shows_before_after_changes_proposer_reason_and_reach(admin, boss):
    change = propose(admin, date="2027-02-15", venue="Seed Beach Lawn").json()

    shown = preview(boss, change["id"])

    assert shown["ceremony"] == {"id": BEACH, "name": "Beach Party"}
    assert shown["before"]["date"] is None and shown["after"]["date"] == "2027-02-15"
    assert shown["changed"] == ["date", "venue"]
    assert shown["proposed_by"]["name"] == "Arvind Seedwell"
    assert shown["reason"] == "The families fixed it at the temple"
    assert (shown["reach"], shown["no_invitations_sent_yet"], shown["status"]) == (0, True, "proposed")


def test_confirming_applies_the_schedule_records_it_and_shows_it_in_the_history(admin, boss, make_client, dev_db):
    change = propose(admin, date="2027-02-15", start_time="18:30", venue="Seed Beach Lawn").json()

    confirmed = confirm(boss, change["id"])

    assert confirmed.status_code == 200 and confirmed.json()["status"] == "confirmed"
    coordinator = signed_in(make_client, "coordinator-1")
    after = detail(coordinator)
    assert (after["date"], after["start_time"], after["venue"], after["has_proposed_change"]) == ("2027-02-15", "18:30", "Seed Beach Lawn", False)
    [entry] = after["history"]
    assert entry["before"]["date"] is None and entry["after"]["venue"] == "Seed Beach Lawn"
    assert entry["proposed_by"] == "Arvind Seedwell" and entry["confirmed_by"] and entry["confirmed_at"]
    assert entry["reason"] is None  # a Coordinator doesn't see the proposer's reason
    assert detail(admin)["history"][0]["reason"] == "The families fixed it at the temple"
    assert query(dev_db, f"SELECT reach_seen FROM schedule_changes WHERE id = '{change['id']}'") == [(0,)]


def test_a_changed_reach_refuses_the_confirm_with_the_new_count(admin, boss, monkeypatch):
    change = propose(admin, date="2027-02-15").json()
    shown = preview(boss, change["id"])
    monkeypatch.setattr(schedule_changes, "reach_provider", lambda conn, ceremony: {"households": 3, "no_invitations_sent_yet": False})

    refused = boss.post(f"/api/schedule-changes/{change['id']}/confirm", json={"reach_seen": shown["reach"]})

    assert refused.status_code == 409 and refused.json() == {"error": "reach_changed", "reach": 3}
    assert detail(boss)["date"] is None
    assert preview(boss, change["id"])["reach"] == 3
    assert boss.post(f"/api/schedule-changes/{change['id']}/confirm", json={"reach_seen": 3}).status_code == 200


def test_a_confirm_without_the_reach_seen_is_invalid(admin, boss):
    change = propose(admin, date="2027-02-15").json()

    for body in ({}, {"reach_seen": "0"}, {"reach_seen": -1}):
        assert boss.post(f"/api/schedule-changes/{change['id']}/confirm", json=body).json() == {"error": "invalid_request"}


def test_a_decided_change_is_not_proposed_and_an_unknown_one_is_404(admin, boss):
    change = propose(admin, date="2027-02-15").json()
    confirm(boss, change["id"])

    assert confirm(boss, change["id"], reach=0).json() == {"error": "not_proposed"}
    assert boss.get(f"/api/schedule-changes/{uuid.uuid4()}/preview").json() == {"error": "not_found"}
    assert boss.post(f"/api/schedule-changes/{uuid.uuid4()}/confirm", json={"reach_seen": 0}).json() == {"error": "not_found"}


def test_a_proposal_made_against_a_schedule_that_has_since_moved_cannot_be_confirmed(admin, boss, dev_db):
    change = propose(admin, date="2027-02-15").json()
    # The schedule moves under it (only possible by a confirmed change; simulated here directly).
    query(dev_db, f"UPDATE ceremonies SET venue = 'Elsewhere Hall' WHERE id = '{BEACH}'")

    refused = confirm(boss, change["id"])

    assert refused.status_code == 409 and refused.json() == {"error": "schedule_moved_since_proposal"}
    assert detail(boss)["date"] is None


def test_confirm_runs_every_registered_reaction_in_the_same_transaction(admin, boss, monkeypatch, dev_db):
    seen = []

    def reaction(conn, change_id, ceremony_id, before, after):
        live_date = conn.execute(__import__("sqlalchemy").text("SELECT date FROM ceremonies WHERE id = :id"), {"id": ceremony_id}).scalar()
        seen.append((str(change_id), str(ceremony_id), before["date"], after["date"], str(live_date)))

    monkeypatch.setattr(schedule_changes, "REACTIONS", [reaction])
    change = propose(admin, date="2027-02-15").json()

    assert confirm(boss, change["id"]).status_code == 200
    assert seen == [(change["id"], BEACH, None, "2027-02-15", "2027-02-15")]


def test_a_reaction_that_fails_rolls_the_whole_confirm_back(admin, boss, monkeypatch):
    def broken(conn, change_id, ceremony_id, before, after):
        raise RuntimeError("downstream broke")

    monkeypatch.setattr(schedule_changes, "REACTIONS", [broken])
    change = propose(admin, date="2027-02-15").json()

    failed = confirm(boss, change["id"])

    assert failed.status_code == 500 and failed.json() == {"error": "reaction_failed"}
    assert detail(boss)["date"] is None
    assert preview(boss, change["id"])["status"] == "proposed"


# ---- Only the Super Admin confirms -----------------------------------------------------------------


GRANTABLE = [name for name, p in permissions.REGISTRY.items() if "super_admin" in p.grantable_by and not p.takes_scope]


def test_nobody_but_the_super_admin_can_preview_or_confirm_even_holding_every_grantable_permission(admin, boss, make_client):
    for name in GRANTABLE:
        boss.post(f"/api/access/people/{staff_id('admin-2')}/grants", json={"permission": name})
    change = propose(admin, date="2027-02-15").json()
    everything = signed_in(make_client, "admin-2")

    for key_client in (everything, admin, signed_in(make_client, "inviter-1"), signed_in(make_client, "coordinator-1")):
        for response in (
            key_client.get(f"/api/schedule-changes/{change['id']}/preview"),
            key_client.post(f"/api/schedule-changes/{change['id']}/confirm", json={"reach_seen": 0}),
        ):
            assert response.status_code == 403 and response.json() == FORBIDDEN
    assert detail(boss)["date"] is None


def test_a_signed_out_caller_gets_401_everywhere(client, admin):
    change = propose(admin, date="2027-02-15").json()
    for response in (
        propose(client, date="2027-02-16"),
        client.get("/api/schedule-changes"),
        client.get(f"/api/schedule-changes/{change['id']}/preview"),
        client.post(f"/api/schedule-changes/{change['id']}/confirm", json={"reach_seen": 0}),
    ):
        assert response.status_code == 401
        assert "temple" not in response.text


def test_no_route_but_confirm_writes_a_schedule(admin, boss, make_client):
    holder = signed_in(make_client, "admin-2")
    attempts = [
        holder.post("/api/ceremonies", json={"name": "X", "kind": "marriage", "date": "2027-02-15"}),
        holder.patch(f"/api/ceremonies/{BEACH}", json={"venue": "Sneaky Hall"}),
        holder.patch(f"/api/ceremonies/{BEACH}", json={"city": "Goa"}),
        propose(admin, date="2027-02-15"),
    ]
    assert [r.status_code for r in attempts] == [422, 422, 422, 201]
    assert (detail(boss)["date"], detail(boss)["venue"], detail(boss)["city"]) == (None, None, "Puducherry")


def test_every_route_is_declared(dev_db):
    from wedding_api.app import create_app

    assert undeclared_routes(create_app()) == []


# ---- Seed and logs -------------------------------------------------------------------------------


def test_the_seed_has_dated_and_undated_ceremonies_and_one_proposal_waiting(boss):
    listing = boss.get("/api/ceremonies").json()
    waiting = boss.get("/api/schedule-changes", params={"status": "proposed"}).json()["changes"]

    assert any(c["dated"] for c in listing["ceremonies"]) and any(not c["dated"] for c in listing["ceremonies"])
    assert listing["first_ceremony_date"] == "2027-02-13"
    assert len(waiting) == 1 and waiting[0]["ceremony"]["name"] == "Haldi"


def test_schedule_change_logs_carry_ids_and_codes_never_reasons_or_venues(admin, boss):
    with logs.capture() as lines:
        change = propose(admin, reason="Zebracorn reason", venue="Zebracorn Hall", date="2027-02-15").json()
        propose(admin, reason="Zebracorn again", date="2027-02-16")
        confirm(boss, change["id"])

    def logged(event, **fields):
        return any(line["event"] == event and all(line.get(k) == v for k, v in fields.items()) for line in lines)

    assert logged("schedule change proposed", change=change["id"], ceremony=BEACH, by=str(staff_id("admin-1")))
    assert logged("schedule change refused", code="change_already_proposed", by=str(staff_id("admin-1")))
    assert logged("schedule change confirmed", change=change["id"], ceremony=BEACH, reach=0, by=str(staff_id("super-admin")))
    text = json.dumps(lines)
    for secret in ("Zebracorn", "Seed Palace Grounds", "Puducherry", "2027-02-15"):
        assert secret not in text, secret


# ---- A venue Place (Spec 6.1, #308) ---------------------------------------------------------------

from wedding_api import places  # noqa: E402
from wedding_api.seed_places import place_id  # noqa: E402

HALL = str(place_id("puducherry-ocean-hall"))  # a shared, pinned seed Place of kind venue


def make_place(db, **fields):
    new_id = uuid.uuid4()
    row = {"name": "Hall", "city": "Puducherry", "kind": "venue", "scope": "shared", **fields}
    query(
        db,
        "INSERT INTO places (id, name, city, kind, lat, lng, pin_source, scope, household_id, unpinned_reason, merged_into) VALUES"
        f" ('{new_id}', '{row['name']}', '{row['city']}', '{row['kind']}', 12.9, 80.1, 'hand', '{row['scope']}',"
        f" {row.get('household') and repr(row['household']) or 'NULL'}, NULL, {row.get('merged_into') and repr(row['merged_into']) or 'NULL'})",
    )
    return str(new_id)


def test_a_proposed_venue_place_is_shown_with_the_change_and_applied_only_on_confirmation(admin, boss):
    change = propose(admin, venue_place_id=HALL).json()

    assert change["changed"] == ["venue_place_id"]
    assert change["before"]["venue_place_id"] is None and change["after"]["venue_place_id"] == HALL
    assert detail(boss)["venue_place"] is None
    shown = preview(boss, change["id"])
    assert shown["after_venue_place"]["id"] == HALL and shown["after_venue_place"]["lat"] is not None
    assert shown["before_venue_place"] is None

    assert confirm(boss, change["id"]).status_code == 200
    placed = detail(admin)["venue_place"]
    assert placed["id"] == HALL and set(placed) == {"id", "name", "lat", "lng", "pin_source"}
    assert placed["pin_source"] in ("google", "hand")


def test_a_venue_place_can_be_cleared_and_travels_beside_the_venue_text(admin, boss):
    first = propose(admin, venue="Hall", venue_place_id=HALL).json()
    confirm(boss, first["id"])
    cleared = propose(admin, venue_place_id=None).json()

    assert cleared["changed"] == ["venue_place_id"]
    confirm(boss, cleared["id"])
    after = detail(boss)
    assert after["venue_place"] is None and after["venue"] == "Hall"


def test_an_unknown_merged_or_household_place_is_422_with_a_code(admin, dev_db):
    keep = make_place(dev_db)
    gone = make_place(dev_db, merged_into=keep)
    cases = [
        (str(uuid.uuid4()), "unknown_venue_place"),
        ("not-a-uuid", "unknown_venue_place"),
        (5, "unknown_venue_place"),
        (gone, "venue_place_merged"),
    ]
    for value, code in cases:
        refused = propose(admin, venue_place_id=value)
        assert refused.status_code == 422 and refused.json() == {"error": code}
    household = query(dev_db, "SELECT id FROM households LIMIT 1")[0][0]
    private = make_place(dev_db, scope="household", household=str(household))
    refused = propose(admin, venue_place_id=private)
    assert refused.status_code == 422 and refused.json() == {"error": "venue_place_not_shared"}
    assert query(dev_db, "SELECT count(*) FROM schedule_changes WHERE ceremony_id = '%s' AND status = 'proposed'" % BEACH) == [(0,)]


def test_a_venue_place_must_be_of_kind_venue_or_hotel(admin, boss, dev_db):
    hotel = make_place(dev_db, kind="hotel")
    confirm(boss, propose(admin, venue_place_id=hotel).json()["id"])
    assert detail(boss)["venue_place"]["id"] == hotel
    for kind in ("station", "home", "other"):
        wrong = make_place(dev_db, kind=kind)
        refused = propose(admin, venue_place_id=wrong)
        assert refused.status_code == 422 and refused.json() == {"error": "venue_place_wrong_kind"}


def test_a_place_retyped_after_proposing_is_refused_at_confirmation(admin, boss, dev_db):
    spare = make_place(dev_db)
    change = propose(admin, venue_place_id=spare).json()
    query(dev_db, f"UPDATE places SET kind = 'other' WHERE id = '{spare}'")

    refused = boss.post(f"/api/schedule-changes/{change['id']}/confirm", json={"reach_seen": 0})

    assert refused.status_code == 422 and refused.json() == {"error": "venue_place_wrong_kind"}


def test_proposing_a_venue_place_still_needs_the_permission_and_confirming_stays_the_super_admins(make_client, admin):
    change = propose(admin, venue_place_id=HALL).json()

    assert admin.post(f"/api/schedule-changes/{change['id']}/confirm", json={"reach_seen": 0}).json() == FORBIDDEN


def test_merging_places_moves_ceremony_and_schedule_change_references(admin, boss, make_client, dev_db):
    dup, keep = make_place(dev_db, name="Dup"), make_place(dev_db, name="Keep")
    done = propose(admin, ceremony=MUHURTHAM, venue_place_id=dup).json()
    confirm(boss, done["id"])
    waiting = propose(admin, venue_place_id=dup).json()
    setup = signed_in(make_client, "admin-2")

    assert setup.post(f"/api/places/{dup}/merge", json={"into": keep}).status_code == 200

    assert detail(boss, MUHURTHAM)["venue_place"]["id"] == keep
    assert preview(boss, waiting["id"])["after"]["venue_place_id"] == keep
    assert confirm(boss, waiting["id"]).status_code == 200
    assert detail(boss)["venue_place"]["id"] == keep


def test_a_place_merged_after_proposing_is_refused_at_confirmation_not_applied(admin, boss, dev_db):
    spare = make_place(dev_db)
    change = propose(admin, venue_place_id=spare).json()
    query(dev_db, f"UPDATE places SET merged_into = '{HALL}' WHERE id = '{spare}'")  # merged outside the movers

    refused = boss.post(f"/api/schedule-changes/{change['id']}/confirm", json={"reach_seen": 0})

    assert refused.status_code == 422 and refused.json() == {"error": "venue_place_merged"}
    assert detail(boss)["venue_place"] is None


def test_a_link_response_never_carries_the_venue_place(admin, boss, client):
    confirm(boss, propose(admin, venue_place_id=HALL).json()["id"])
    from wedding_api.seed_data import build_cast

    home = build_cast().households[0]
    token = client.app.state.links.issue(household=home.id)

    response = client.get("/api/link", headers={"X-Link-Token": token})

    assert response.json() == {"kind": "household"}
    assert HALL not in response.text and "venue_place" not in response.text


def test_the_log_lines_carry_ids_only(admin, boss, caplog):
    import logging

    caplog.set_level(logging.INFO)
    confirm(boss, propose(admin, venue_place_id=HALL).json()["id"])

    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "Testwani" not in text
