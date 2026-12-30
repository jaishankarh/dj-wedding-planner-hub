"""Super Admin Override on a View ID Proofs grant, with the lock check and lift (Spec 1.2, #133),
through the HTTP API against a real PostgreSQL with the seed wedding."""

import json

import pytest
from fastapi.testclient import TestClient

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, permissions
from wedding_api.app import create_app
from wedding_api.route_policy import require_super_admin, undeclared_routes
from wedding_api.seed_data import KNOWN_SEED_STAFF, staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
OVERRIDDEN = {"error": "overridden", "message": "The Super Admin set this. Only they can change it."}
KIND = "view_id_proofs"
REASON = "Seed reason: the hotel desk asked for fewer eyes"


@pytest.fixture(autouse=True)
def no_example_grants(dev_db):
    query(dev_db, "DELETE FROM grants")


def pid(key):
    return str(staff_id(key))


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


def override(who, key, value, reason=None):
    body = {"kind": KIND, "target": pid(key), "value": value}
    if reason is not None:
        body["reason"] = reason
    return who.post("/api/overrides", json=body)


def change(who, key, value, reason=None):
    return who.put(f"/api/overrides/{KIND}/{pid(key)}", json={"value": value, **({"reason": reason} if reason else {})})


def lift(who, key, note=None):
    return who.post(f"/api/overrides/{KIND}/{pid(key)}/lift", json={"note": note} if note else {})


def give(who, key, scope="all"):
    return who.post(f"/api/access/people/{pid(key)}/grants", json={"permission": "view_id_proofs", "scope": scope})


def holder(who, key):
    found = [h for h in who.get("/api/directory/id-proof-holders").json()["holders"] if h["person_id"] == pid(key)]
    return found[0] if found else None


def directory_entry(who, key):
    return next(p for p in who.get("/api/directory/staff").json()["people"] if p["id"] == pid(key))


def holds(make_client, key):
    person = signed_in(make_client, key)
    return person.get("/api/my-access").json()


# ---- Overriding ---------------------------------------------------------------------------------


def test_the_super_admin_overrides_to_held_for_chosen_hotels_through_the_grant_service(boss, admin, make_client):
    made = override(boss, "inviter-1", {"held": True, "scope": ["hotel-a", "hotel-b"]}, REASON)

    assert made.status_code == 201
    assert made.json()["value"] == {"held": True, "scope": ["hotel-a", "hotel-b"]}
    assert made.json()["previous"] == {"held": False, "scope": None}
    assert made.json()["reason"] == REASON
    assert holder(admin, "inviter-1")["scope"] == ["hotel-a", "hotel-b"]
    history = boss.get(f"/api/access/history?person={pid('inviter-1')}").json()["events"]
    assert [(e["event"], e["permission"], e["by"]) for e in history] == [("granted", "view_id_proofs", KNOWN_SEED_STAFF["name"])]
    access = holds(make_client, "inviter-1")
    assert "view_id_proofs" in access["permissions"]


def test_the_super_admin_overrides_to_not_held_and_the_grant_is_revoked(boss, admin):
    assert give(admin, "coordinator-1").status_code == 201

    made = override(boss, "coordinator-1", {"held": False})

    assert made.status_code == 201 and made.json()["previous"] == {"held": True, "scope": "all"}
    assert holder(admin, "coordinator-1") is None
    events = boss.get(f"/api/access/history?person={pid('coordinator-1')}").json()["events"]
    assert [e["event"] for e in events] == ["revoked", "granted"]


def test_an_admin_cannot_grant_or_revoke_for_an_overridden_person_and_nothing_changes(boss, admin):
    assert override(boss, "inviter-1", {"held": False}).status_code == 201

    refused = give(admin, "inviter-1")

    assert refused.status_code == 409 and refused.json() == OVERRIDDEN
    assert holder(admin, "inviter-1") is None

    assert change(boss, "inviter-1", {"held": True, "scope": "all"}).status_code == 200
    grant_id = holder(admin, "inviter-1")["grant_id"]
    refused = admin.post(f"/api/access/grants/{grant_id}/revoke", json={})
    assert refused.status_code == 409 and refused.json() == OVERRIDDEN
    assert holder(admin, "inviter-1") is not None


def test_changing_an_overridden_value_keeps_it_overridden(boss, admin):
    override(boss, "inviter-2", {"held": True, "scope": "all"})

    changed = change(boss, "inviter-2", {"held": True, "scope": ["hotel-z"]}, "Narrowed")

    assert changed.status_code == 200 and changed.json()["value"] == {"held": True, "scope": ["hotel-z"]}
    assert holder(admin, "inviter-2")["scope"] == ["hotel-z"]
    assert give(admin, "inviter-2").status_code == 409


def test_one_live_override_per_value(boss):
    assert override(boss, "inviter-1", {"held": False}).status_code == 201

    again = override(boss, "inviter-1", {"held": True, "scope": "all"})

    assert again.status_code == 409 and again.json()["error"] == "already_overridden"


def test_changing_or_lifting_a_value_that_is_not_overridden_is_refused(boss):
    for response in (change(boss, "inviter-1", {"held": False}), lift(boss, "inviter-1")):
        assert response.status_code == 409 and response.json()["error"] == "not_overridden"


def test_lifting_keeps_the_value_and_admins_may_act_again(boss, admin):
    override(boss, "inviter-3", {"held": True, "scope": ["hotel-q"]})

    lifted = lift(boss, "inviter-3", "Families agreed")

    assert lifted.status_code == 200 and lifted.json()["lifted_at"]
    assert holder(admin, "inviter-3")["scope"] == ["hotel-q"]  # kept, not put back
    assert directory_entry(admin, "inviter-3")["override"] is None
    revoked = admin.post(f"/api/access/grants/{holder(admin, 'inviter-3')['grant_id']}/revoke", json={})
    assert revoked.status_code == 200
    assert lift(boss, "inviter-3").status_code == 409
    assert override(boss, "inviter-3", {"held": False}).status_code == 201  # and may override again


def test_the_super_admin_may_still_use_the_ordinary_routes_on_an_overridden_person(boss, admin):
    override(boss, "inviter-1", {"held": False})

    assert give(boss, "inviter-1").status_code == 201


@pytest.mark.parametrize(
    "target, value, status, error",
    [
        ("not-a-person", {"held": False}, 404, "target_not_found"),
        ("00000000-0000-0000-0000-000000000009", {"held": False}, 404, "target_not_found"),
        ("super-admin", {"held": False}, 422, "not_overridable"),
        ("inviter-1", {"held": "yes"}, 422, "invalid_value"),
        ("inviter-1", {"held": True, "scope": []}, 422, "invalid_value"),
        ("inviter-1", {"held": True, "scope": [""]}, 422, "invalid_value"),
        ("inviter-1", {"held": False, "scope": "all"}, 422, "invalid_value"),
        ("inviter-1", "held", 422, "invalid_value"),
    ],
)
def test_bad_targets_and_values_are_refused_and_nothing_changes(boss, admin, target, value, status, error):
    key_or_id = pid(target) if target in ("super-admin", "inviter-1") else target
    refused = boss.post("/api/overrides", json={"kind": KIND, "target": key_or_id, "value": value})

    assert refused.status_code == status and refused.json()["error"] == error
    assert give(admin, "inviter-1").status_code == 201  # not overridden


def test_an_unknown_kind_is_not_found(boss):
    refused = boss.post("/api/overrides", json={"kind": "no_such_kind", "target": pid("inviter-1"), "value": {"held": False}})

    assert refused.status_code == 404 and refused.json()["error"] == "kind_not_found"
    assert boss.post(f"/api/overrides/no_such_kind/{pid('inviter-1')}/lift", json={}).status_code == 404


def test_a_reason_longer_than_200_characters_is_refused(boss):
    assert override(boss, "inviter-1", {"held": False}, "x" * 201).status_code == 422


# ---- Who may override --------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_nobody_but_the_super_admin_may_override_change_or_lift(make_client, boss, key):
    override(boss, "inviter-2", {"held": False})
    person = signed_in(make_client, key)

    for response in (
        override(person, "coordinator-2", {"held": True, "scope": "all"}),
        change(person, "inviter-2", {"held": True, "scope": "all"}),
        lift(person, "inviter-2"),
    ):
        assert response.status_code == 403 and response.json() == FORBIDDEN
    assert directory_entry(signed_in(make_client, "admin-1"), "inviter-2")["override"] is not None


def test_a_person_granted_every_grantable_permission_still_cannot_override(make_client, boss):
    for name, entry in permissions.REGISTRY.items():
        if entry.grantable_by and "admin" not in entry.default_roles and name != "enter_rsvps":  # an Admin default by the stored rule
            assert boss.post(f"/api/access/people/{pid('admin-2')}/grants", json={"permission": name}).status_code == 201, name
    person = signed_in(make_client, "admin-2")

    refused = override(person, "inviter-1", {"held": False})

    assert refused.status_code == 403 and refused.json() == FORBIDDEN


def test_a_signed_out_caller_gets_401(client):
    for response in (
        override(client, "inviter-1", {"held": False}),
        change(client, "inviter-1", {"held": False}),
        lift(client, "inviter-1"),
    ):
        assert response.status_code == 401


def test_override_is_still_not_a_permission(boss):
    assert not [name for name in permissions.REGISTRY if "override" in name]
    assert not [n for n in boss.get("/api/my-access").json()["permissions"] if "override" in n]
    assert not [p for p in boss.get("/api/access/permissions").json()["permissions"] if "override" in p["name"]]
    refused = boss.post(f"/api/access/people/{pid('admin-1')}/grants", json={"permission": "super_admin_override"})
    assert refused.status_code == 400 and refused.json() == {"error": "not_grantable"}


# ---- What Admins see ----------------------------------------------------------------------------


def test_admins_see_the_marker_and_date_but_never_the_reason(boss, admin):
    made = override(boss, "inviter-1", {"held": True, "scope": "all"}, REASON).json()

    entry = directory_entry(admin, "inviter-1")
    held = holder(admin, "inviter-1")

    assert entry["override"] == {"since": made["set_at"]} and held["override"] == {"since": made["set_at"]}
    assert directory_entry(admin, "inviter-2")["override"] is None
    for body in (admin.get("/api/directory/staff").text, admin.get("/api/directory/id-proof-holders").text):
        assert REASON not in body


def test_overrides_log_ids_and_kind_names_only(boss, admin):
    with logs.capture() as lines:
        override(boss, "inviter-1", {"held": True, "scope": ["hotel-secret-1"]}, REASON)
        give(admin, "inviter-1")
        change(boss, "inviter-1", {"held": True, "scope": ["hotel-secret-2"]}, REASON)
        lift(boss, "inviter-1", "Seed lift note")
        admin.post("/api/overrides", json={"kind": KIND, "target": pid("inviter-2"), "value": {"held": False}})

    def logged(event, **fields):
        return any(line["event"] == event and all(line.get(k) == v for k, v in fields.items()) for line in lines)

    who = {"kind": KIND, "target": pid("inviter-1")}
    assert logged("override set", **who, by=pid("super-admin"))
    assert logged("override lifted", **who, by=pid("super-admin"))
    assert logged("override refused", **who, by=pid("admin-1"))
    assert logged("permission refused", user=pid("admin-1"), permission="super_admin_only", route="/api/overrides")
    text = json.dumps(lines)
    for secret in (REASON, "Seed lift note", "hotel-secret-1", "hotel-secret-2", KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], "Nikhil Fakename"):
        assert secret not in text, secret


# ---- Route policy: SUPER_ADMIN_ONLY --------------------------------------------------------------


def test_the_override_routes_are_declared_super_admin_only(dev_db):
    from wedding_api.route_policy import SUPER_ADMIN_ONLY

    assert {("POST", "/api/overrides"), ("PUT", "/api/overrides/{kind}/{target}"), ("POST", "/api/overrides/{kind}/{target}/lift")} <= SUPER_ADMIN_ONLY
    assert undeclared_routes(create_app()) == []


def test_a_super_admin_only_route_must_be_listed_and_a_listed_one_must_use_the_dependency(dev_db, monkeypatch):
    from wedding_api import route_policy

    app = create_app()

    @app.get("/api/test-only/boss-thing")
    def boss_thing(user=require_super_admin()):
        return {}

    @app.get("/api/test-only/listed-but-open")
    def listed_but_open():
        return {}

    assert undeclared_routes(app) == ["GET /api/test-only/boss-thing", "GET /api/test-only/listed-but-open"]
    monkeypatch.setattr(
        route_policy, "SUPER_ADMIN_ONLY",
        route_policy.SUPER_ADMIN_ONLY | {("GET", "/api/test-only/boss-thing"), ("GET", "/api/test-only/listed-but-open")},
    )
    assert undeclared_routes(app) == ["GET /api/test-only/listed-but-open"]


def test_a_super_admin_only_route_refuses_everyone_else_with_the_fixed_403(dev_db):
    app = create_app()

    @app.get("/api/test-only/boss-thing")
    def boss_thing(user=require_super_admin()):
        return {"ok": True}

    boss, admin = (TestClient(app, base_url="https://testserver") for _ in range(2))
    sign_in_as(boss, "super-admin")
    sign_in_as(admin, "admin-1")

    assert boss.get("/api/test-only/boss-thing").json() == {"ok": True}
    refused = admin.get("/api/test-only/boss-thing")
    assert refused.status_code == 403 and refused.json() == FORBIDDEN


# ---- #139: Overrides screen reads, history and the kit for later slices --------------------------

from override_contract import contract_failures  # noqa: E402
from wedding_api import overrides  # noqa: E402


def test_the_super_admin_lists_the_registered_kinds(boss):
    kinds = boss.get("/api/overrides/kinds").json()["kinds"]

    assert {"name": KIND, "label": "View ID Proofs", "target_label": "Person"} in kinds
    assert len(kinds) == len(overrides.REGISTRY)


def test_the_live_overrides_list_names_the_item_the_value_when_and_the_reason(boss):
    override(boss, "inviter-1", {"held": True, "scope": ["hotel-a"]}, REASON)
    override(boss, "inviter-2", {"held": False})
    override(boss, "inviter-3", {"held": False})
    lift(boss, "inviter-3")

    live = boss.get("/api/overrides").json()["overrides"]

    assert [(o["target_name"], o["value_label"]) for o in live] == [("Shruti Pretendia", "Not held"), ("Nikhil Fakename", "Held, hotels: hotel-a")]
    assert live[1]["reason"] == REASON and live[1]["kind_label"] == "View ID Proofs" and live[1]["set_at"]
    assert boss.get(f"/api/overrides?kind={KIND}").json()["overrides"] == live
    assert boss.get("/api/overrides?kind=no_such_kind").status_code == 404


def test_the_history_shows_overridden_changed_and_lifted_newest_first_with_the_earlier_value(boss):
    override(boss, "inviter-1", {"held": True, "scope": "all"}, REASON)
    change(boss, "inviter-1", {"held": False})
    lift(boss, "inviter-1", "Seed lift note")
    override(boss, "inviter-2", {"held": False})

    events = boss.get(f"/api/overrides/history?kind={KIND}&target={pid('inviter-1')}").json()["events"]

    assert [(e["event"], e["old_label"], e["new_label"]) for e in events] == [
        ("lifted", "Not held", "Not held"),
        ("changed", "Held, all hotels", "Not held"),
        ("overridden", "Not held", "Held, all hotels"),
    ]
    assert events[0]["note"] == "Seed lift note" and events[2]["note"] == REASON
    assert all(e["by"] == KNOWN_SEED_STAFF["name"] and e["target_name"] == "Nikhil Fakename" for e in events)
    assert len(boss.get("/api/overrides/history").json()["events"]) == 4


@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_nobody_else_sees_the_overrides_or_their_history(make_client, boss, key):
    override(boss, "inviter-2", {"held": False}, REASON)
    person = signed_in(make_client, key)

    for path in ("/api/overrides", "/api/overrides/kinds", "/api/overrides/history", f"/api/overrides/history?kind={KIND}"):
        refused = person.get(path)
        assert refused.status_code == 403 and refused.json() == FORBIDDEN, path


def test_signed_out_callers_get_401_on_the_override_reads(client):
    for path in ("/api/overrides", "/api/overrides/kinds", "/api/overrides/history"):
        assert client.get(path).status_code == 401


@pytest.mark.parametrize("name", sorted(overrides.REGISTRY))
def test_every_registered_kinds_write_routes_refuse_others_while_overridden(dev_db, name):
    assert contract_failures(create_app(), overrides.REGISTRY[name]) == []


def _test_kind(app, store, asks_lock):
    """A kind registered by a test, with one write route on `app` that does or doesn't ask the lock check."""
    from wedding_api import override_lock
    from wedding_api.route_policy import require

    @app.post("/api/test-only/things/{thing}")
    def write_thing(thing: str, body: dict, user=require("view_staff_directory")):
        with app.state.engine.begin() as conn:
            if asks_lock:
                try:
                    override_lock.check(conn, "test_thing", thing, user)
                except override_lock.Overridden:
                    from fastapi.responses import JSONResponse

                    return JSONResponse(override_lock.OVERRIDDEN_BODY, status_code=409)
        store[thing] = body.get("value")
        return {"ok": True}

    return overrides.Kind(
        name="test_thing", label="Test thing", target_label="Thing",
        describe=lambda conn, t: "Thing one" if t == "t1" else None,
        read=lambda conn, t: store.get(t), validate=lambda v: v,
        apply=lambda conn, t, v, by: store.__setitem__(t, v),
        write_routes=(overrides.WriteRoute("POST", "/api/test-only/things/{thing}", 1, lambda conn, t: (f"/api/test-only/things/{t}", {"value": 2})),),
        contract_target=lambda conn: "t1",
    )


@pytest.mark.parametrize("asks_lock", [True, False])
def test_the_contract_fails_a_kind_whose_write_route_skips_the_lock_check(dev_db, monkeypatch, asks_lock):
    app = create_app()
    kind = _test_kind(app, {}, asks_lock)
    monkeypatch.setitem(overrides.REGISTRY, kind.name, kind)

    failures = contract_failures(app, kind)

    if asks_lock:
        assert failures == []
    else:
        assert failures == ["test_thing: POST /api/test-only/things/{thing} answered HTTP 200, not 409 overridden"]


def test_a_kind_must_list_the_routes_that_write_it():
    with pytest.raises(ValueError):
        overrides.register(overrides.Kind(
            name="no_routes", label="x", target_label="x", describe=lambda c, t: None, read=lambda c, t: None,
            validate=lambda v: v, apply=lambda c, t, v, b: None,
        ))
