"""Admins manage Circles, Own Households and Proposers (Spec 2.2, #131).

Signed in as seeded staff through the HTTP API against a real PostgreSQL with the seed wedding.
`inviter-1` and `inviter-2` report to `admin-1`; the Known Seed Guest's Household is accepted under
`inviter-1`. The seed gives `inviter-3` an Own Household and an Admin-added entry.
"""

import json

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_proposals import FORBIDDEN, NOT_FOUND, family, pid, propose, who  # noqa: F401
from wedding_api import logs, permissions
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers

CAST = build_cast("standard")
PROPOSERS = household_proposers(CAST)
KNOWN = CAST.households[0]  # accepted under inviter-1
UNDER_2 = next(h for h in CAST.households if PROPOSERS[h.key] == "inviter-2")


def rows(db_url, sql):
    engine = sa.create_engine(db_url)
    with engine.connect() as conn:
        found = conn.execute(sa.text(sql)).all()
    engine.dispose()
    return found


def panel(c, key):
    r = c.get(f"/api/circles/{pid(key)}")
    assert r.status_code == 200, r.text
    return {h["id"]: h for h in r.json()["households"]}


def my_circle(c):
    return {h["id"]: h for h in c.get("/api/circle").json()["households"]}


def add(c, key, household_id):
    return c.post(f"/api/circles/{pid(key)}/households", json={"household_id": str(household_id)})


def remove(c, key, household_id):
    return c.post(f"/api/circles/{pid(key)}/households/{household_id}/remove", json={})


def mark_own(c, key, household_id):
    return c.post(f"/api/circles/{pid(key)}/own", json={"household_id": str(household_id)})


def change_proposer(c, household_id, key):
    return c.post(f"/api/circles/households/{household_id}/proposer", json={"proposer_id": pid(key)})


def history(db_url, household_id, event):
    return rows(db_url, f"SELECT actor_id, proposers FROM planning_history WHERE household_id = '{household_id}' AND event = '{event}' ORDER BY seq")


# --- The Permission -------------------------------------------------------------------------


def test_manage_circles_is_an_admin_default_and_the_super_admin_holds_it(who):
    assert permissions.REGISTRY["manage_circles"].default_roles == frozenset({"admin"})
    held = lambda key: who(key).get("/api/my-access").json()["permissions"]  # noqa: E731
    assert "manage_circles" in held("admin-1") and "manage_circles" in held("super-admin")
    assert "manage_circles" not in held("inviter-1") and "manage_circles" not in held("coordinator-1")


# --- The panel and the seed -----------------------------------------------------------------


def test_the_panel_shows_each_household_with_its_reasons(who):
    shown = panel(who("admin-1"), "inviter-1")

    assert str(KNOWN.id) in shown and shown[str(KNOWN.id)]["reasons"] == ["accepted_under_you"]
    assert shown[str(KNOWN.id)]["entry"] is None
    assert {h["id"] for h in who("inviter-1").get("/api/circle").json()["households"]} == set(shown)


def test_the_seed_gives_an_inviter_an_own_household_and_an_admin_added_entry(who):
    mine = my_circle(who("inviter-3"))
    reasons = sorted(r for h in mine.values() for r in h["reasons"])

    assert "own_household" in reasons and "added_by_admin" in reasons
    shown = panel(who("admin-1"), "inviter-3")
    assert sorted(h["entry"] for h in shown.values() if h["entry"]) == ["added", "own"]


def test_the_people_list_for_the_panel_has_each_person_who_may_propose_with_their_usage(who):
    r = who("admin-1").get("/api/circles")

    assert r.status_code == 200
    people = {p["id"]: p for p in r.json()["people"]}
    assert pid("inviter-1") in people and pid("coordinator-1") not in people
    assert people[pid("inviter-1")]["quota"] == 40 and people[pid("inviter-1")]["used"] >= 1
    assert pid("inviter-deactivated") not in people or people[pid("inviter-deactivated")]["active"] is False


# --- Add and remove -------------------------------------------------------------------------


def test_an_added_household_is_in_the_inviters_circle_on_their_next_request_and_can_be_opened(who):
    inviter, admin = who("inviter-1"), who("admin-1")
    assert str(UNDER_2.id) not in my_circle(inviter) and inviter.get(f"/api/circle/{UNDER_2.id}").status_code == 404

    added = add(admin, "inviter-1", UNDER_2.id)

    assert added.status_code == 201, added.text
    assert my_circle(inviter)[str(UNDER_2.id)]["reasons"] == ["added_by_admin"]
    assert inviter.get(f"/api/circle/{UNDER_2.id}").status_code == 200


def test_removing_an_entry_ends_access_on_the_next_request_and_keeps_the_row(who, dev_db):
    inviter, admin = who("inviter-1"), who("admin-1")
    add(admin, "inviter-1", UNDER_2.id)

    removed = remove(admin, "inviter-1", UNDER_2.id)

    assert removed.status_code == 200
    assert str(UNDER_2.id) not in my_circle(inviter)
    assert inviter.get(f"/api/circle/{UNDER_2.id}").status_code == 404
    assert inviter.get(f"/api/circle/{UNDER_2.id}").json() == NOT_FOUND
    (entry,) = rows(dev_db, f"SELECT kind, removed_at IS NOT NULL, removed_by = '{pid('admin-1')}', added_by = '{pid('admin-1')}' FROM circle_entries WHERE household_id = '{UNDER_2.id}'")
    assert tuple(entry) == ("added", True, True, True)


def test_a_removed_household_can_be_added_again_as_a_new_entry(who, dev_db):
    admin = who("admin-1")
    add(admin, "inviter-1", UNDER_2.id)
    remove(admin, "inviter-1", UNDER_2.id)

    assert add(admin, "inviter-1", UNDER_2.id).status_code == 201
    assert rows(dev_db, f"SELECT count(*) FROM circle_entries WHERE household_id = '{UNDER_2.id}'") == [(2,)]


def test_a_household_already_in_the_circle_is_refused_and_so_is_a_second_entry(who):
    admin = who("admin-1")

    assert add(admin, "inviter-1", KNOWN.id).status_code == 409  # accepted under them already
    assert add(admin, "inviter-1", UNDER_2.id).status_code == 201
    again = add(admin, "inviter-1", UNDER_2.id)
    assert again.status_code == 409 and again.json()["error"] == "already_in_circle"


def test_only_accepted_households_can_be_added_and_a_missing_one_is_not_found(who):
    admin = who("admin-1")
    proposed = propose(who("inviter-2"))["id"]

    assert add(admin, "inviter-1", proposed).status_code == 404
    assert add(admin, "inviter-1", "11111111-1111-1111-1111-111111111111").status_code == 404
    assert add(admin, "inviter-1", "not-a-uuid").status_code == 404
    assert admin.post(f"/api/circles/{pid('inviter-1')}/households", json={}).status_code == 422
    assert add(admin, "coordinator-1", UNDER_2.id).status_code == 404  # no Circle for a Coordinator
    assert admin.get("/api/circles/not-a-uuid").status_code == 404


def test_a_household_only_in_the_circle_because_it_was_accepted_under_them_is_not_an_entry_to_remove(who):
    r = remove(who("admin-1"), "inviter-1", KNOWN.id)

    assert r.status_code == 409 and r.json()["error"] == "not_an_entry"


def test_nothing_is_added_for_a_deactivated_inviter_but_their_entries_can_still_be_removed(who):
    boss, admin = who("super-admin"), who("admin-1")
    add(admin, "inviter-1", UNDER_2.id)
    assert boss.post(f"/api/people/{pid('inviter-1')}/deactivate").status_code == 200

    assert add(admin, "inviter-1", KNOWN.id).status_code in (409, 404)
    assert remove(admin, "inviter-1", UNDER_2.id).status_code == 200


# --- Own Household --------------------------------------------------------------------------


def test_marking_an_own_household_shows_the_reason_and_moves_when_marked_again(who, dev_db):
    inviter, admin = who("inviter-1"), who("admin-1")

    assert mark_own(admin, "inviter-1", UNDER_2.id).status_code == 200
    assert my_circle(inviter)[str(UNDER_2.id)]["reasons"] == ["own_household"]

    other = next(h for h in CAST.households if PROPOSERS[h.key] == "admin-2")
    assert mark_own(admin, "inviter-1", other.id).status_code == 200
    mine = my_circle(inviter)
    assert mine[str(other.id)]["reasons"] == ["own_household"] and str(UNDER_2.id) not in mine
    assert rows(dev_db, f"SELECT count(*) FROM circle_entries WHERE inviter_id = '{pid('inviter-1')}' AND kind = 'own' AND removed_at IS NULL") == [(1,)]
    assert rows(dev_db, f"SELECT count(*) FROM circle_entries WHERE inviter_id = '{pid('inviter-1')}' AND kind = 'own'") == [(2,)]


def test_the_own_household_can_be_one_already_accepted_under_the_inviter_with_both_reasons(who):
    admin = who("admin-1")

    assert mark_own(admin, "inviter-1", KNOWN.id).status_code == 200
    assert sorted(my_circle(who("inviter-1"))[str(KNOWN.id)]["reasons"]) == ["accepted_under_you", "own_household"]
    again = mark_own(admin, "inviter-1", KNOWN.id)
    assert again.status_code == 409 and again.json()["error"] == "already_own"


def test_marking_a_household_added_by_an_admin_as_own_replaces_that_entry(who, dev_db):
    admin = who("admin-1")
    add(admin, "inviter-1", UNDER_2.id)

    assert mark_own(admin, "inviter-1", UNDER_2.id).status_code == 200
    assert my_circle(who("inviter-1"))[str(UNDER_2.id)]["reasons"] == ["own_household"]
    assert rows(dev_db, f"SELECT count(*) FROM circle_entries WHERE household_id = '{UNDER_2.id}' AND removed_at IS NULL") == [(1,)]


def test_the_database_allows_one_live_own_household_per_inviter(who, dev_db):
    mark_own(who("admin-1"), "inviter-1", UNDER_2.id)
    engine = sa.create_engine(dev_db)
    with pytest.raises(sa.exc.IntegrityError), engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO circle_entries (id, inviter_id, household_id, kind, added_by) VALUES (gen_random_uuid(), :i, :h, 'own', :i)"
            ),
            {"i": pid("inviter-1"), "h": str(KNOWN.id)},
        )
    engine.dispose()


# --- Planning history -----------------------------------------------------------------------


def test_every_change_is_in_the_planning_history(who, dev_db):
    admin = who("admin-1")
    add(admin, "inviter-1", UNDER_2.id)
    remove(admin, "inviter-1", UNDER_2.id)
    mark_own(admin, "inviter-1", UNDER_2.id)
    change_proposer(admin, UNDER_2.id, "inviter-1")

    for event in ("circle_added", "circle_removed", "own_household_marked"):
        (found,) = history(dev_db, UNDER_2.id, event)
        assert str(found[0]) == pid("admin-1") and [str(p) for p in found[1]] == [pid("inviter-1")]
    (changed,) = history(dev_db, UNDER_2.id, "proposer_changed")
    assert [str(p) for p in changed[1]] == [pid("inviter-2"), pid("inviter-1")]


# --- Change Proposer ------------------------------------------------------------------------


def test_changing_a_proposer_moves_the_household_between_circles_and_usage_on_the_next_request(who):
    admin = who("admin-1")
    before_new = who("inviter-1").get("/api/proposals/mine").json()["quota"]["used"]
    before_old = who("inviter-2").get("/api/proposals/mine").json()["quota"]["used"]

    changed = change_proposer(admin, UNDER_2.id, "inviter-1")

    assert changed.status_code == 200 and changed.json()["proposer"]["id"] == pid("inviter-1")
    assert str(UNDER_2.id) in my_circle(who("inviter-1")) and str(UNDER_2.id) not in my_circle(who("inviter-2"))
    assert who("inviter-1").get("/api/proposals/mine").json()["quota"]["used"] == before_new + 1
    assert who("inviter-2").get("/api/proposals/mine").json()["quota"]["used"] == before_old - 1
    assert admin.get(f"/api/households/{UNDER_2.id}").json()["proposer"]["id"] == pid("inviter-1")


def test_a_new_proposer_at_their_quota_is_refused_over_quota_and_nothing_changes(who):
    admin, boss = who("admin-1"), who("super-admin")
    used = who("inviter-1").get("/api/proposals/mine").json()["quota"]["used"]
    assert boss.put(f"/api/settings/quotas/{pid('inviter-1')}", json={"quota": used}).status_code == 200

    refused = change_proposer(admin, UNDER_2.id, "inviter-1")

    assert refused.status_code == 409 and refused.json()["error"] == "over_quota"
    assert refused.json()["quota"] == used and refused.json()["used"] == used
    assert admin.get(f"/api/households/{UNDER_2.id}").json()["proposer"]["id"] == pid("inviter-2")


def test_the_new_proposer_must_be_an_active_person_who_may_propose(who):
    admin = who("admin-1")

    for person in (pid("coordinator-1"), pid("inviter-deactivated"), "11111111-1111-1111-1111-111111111111", "nope"):
        r = admin.post(f"/api/circles/households/{UNDER_2.id}/proposer", json={"proposer_id": person})
        assert r.status_code == 422 and r.json()["fields"] == {"proposer_id": "not_a_proposer"}, person
    assert admin.post(f"/api/circles/households/{UNDER_2.id}/proposer", json={}).json()["fields"] == {"proposer_id": "required"}
    same = change_proposer(admin, UNDER_2.id, "inviter-2")
    assert same.status_code == 409 and same.json()["error"] == "already_proposer"


def test_only_accepted_households_have_a_proposer_to_change(who):
    proposed = propose(who("inviter-2"))["id"]

    assert change_proposer(who("admin-1"), proposed, "inviter-1").status_code == 404
    assert change_proposer(who("admin-1"), "11111111-1111-1111-1111-111111111111", "inviter-1").status_code == 404


def test_the_super_admin_does_everything_an_admin_can_with_circles(who):
    boss = who("super-admin")

    assert add(boss, "inviter-1", UNDER_2.id).status_code == 201
    assert mark_own(boss, "inviter-2", KNOWN.id).status_code == 200
    assert remove(boss, "inviter-1", UNDER_2.id).status_code == 200
    assert change_proposer(boss, UNDER_2.id, "inviter-1").status_code == 200


# --- A deactivated Inviter ------------------------------------------------------------------


def test_a_deactivated_inviters_waiting_proposals_and_households_stay_until_the_proposer_changes(who):
    boss, admin = who("super-admin"), who("admin-1")
    waiting = propose(who("inviter-2"), phone="98450 33333")["id"]
    accepted_before = who("admin-1").get("/api/quota-usage").json()
    used_before = next(p["used"] for p in accepted_before["people"] if p["id"] == pid("inviter-2"))

    assert boss.post(f"/api/people/{pid('inviter-2')}/deactivate").status_code == 200

    assert waiting in {q["id"] for q in admin.get("/api/acceptance-queue").json()["queue"]}
    usage = next(p for p in admin.get("/api/quota-usage").json()["people"] if p["id"] == pid("inviter-2"))
    assert usage["active"] is False and usage["used"] == used_before
    assert str(UNDER_2.id) in panel(admin, "inviter-2")

    assert change_proposer(admin, UNDER_2.id, "inviter-1").status_code == 200
    usage = next(p for p in admin.get("/api/quota-usage").json()["people"] if p["id"] == pid("inviter-2"))
    assert usage["used"] == used_before - 1
    assert str(UNDER_2.id) not in panel(admin, "inviter-2")


# --- Access ---------------------------------------------------------------------------------

ROUTES = [
    ("GET", "/api/circles", None),
    ("GET", "/api/circles/{p}", None),
    ("POST", "/api/circles/{p}/households", {"household_id": str(UNDER_2.id)}),
    ("POST", "/api/circles/{p}/own", {"household_id": str(UNDER_2.id)}),
    ("POST", "/api/circles/{p}/households/" + str(UNDER_2.id) + "/remove", {}),
    ("POST", "/api/circles/households/" + str(UNDER_2.id) + "/proposer", {"proposer_id": pid("inviter-1")}),
]


def call(c, method, path, body):
    return c.request(method, path.replace("{p}", pid("inviter-1")), json=body)


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_inviters_and_coordinators_cannot_change_circles_or_proposers(who, method, path, body):
    for key in ("inviter-1", "inviter-2", "coordinator-1"):
        r = call(who(key), method, path, body)
        assert r.status_code == 403 and r.json() == FORBIDDEN, key
    assert str(UNDER_2.id) not in my_circle(who("inviter-1"))


@pytest.mark.parametrize("method,path,body", ROUTES)
def test_signed_out_is_401(client, method, path, body):
    assert call(client, method, path, body).status_code == 401


def test_a_removed_entry_is_unreachable_for_the_inviter_but_the_admin_still_reaches_everything(who):
    admin, inviter = who("admin-1"), who("inviter-1")
    add(admin, "inviter-1", UNDER_2.id)
    remove(admin, "inviter-1", UNDER_2.id)

    assert inviter.get(f"/api/circle/{UNDER_2.id}").status_code == 404
    assert inviter.patch(f"/api/circle/{UNDER_2.id}/contacts/{UNDER_2.id}", json={"apps": ["signal"]}).status_code == 404
    assert admin.get(f"/api/households/{UNDER_2.id}").status_code == 200


def test_revoking_manage_circles_by_removing_the_admin_role_stops_the_routes(who, dev_db):
    admin = who("admin-1")
    assert admin.get("/api/circles").status_code == 200
    rows_ = sa.create_engine(dev_db)
    with rows_.begin() as conn:
        conn.execute(sa.text("UPDATE users SET active = false WHERE id = :id"), {"id": pid("admin-1")})
    rows_.dispose()

    assert admin.get("/api/circles").status_code in (401, 403)


# --- Logs -----------------------------------------------------------------------------------


def test_log_lines_carry_ids_only(who):
    admin = who("admin-1")
    with logs.capture() as lines:
        add(admin, "inviter-1", UNDER_2.id)
        mark_own(admin, "inviter-1", KNOWN.id)
        change_proposer(admin, UNDER_2.id, "inviter-1")
        remove(admin, "inviter-1", UNDER_2.id)

    text = json.dumps(lines)
    events = {line["event"] for line in lines}
    assert {"circle entry added", "own household marked", "proposer changed", "circle entry removed"} <= events
    for secret in ("Iyer", "98450", KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["phone"]):
        assert secret not in text
