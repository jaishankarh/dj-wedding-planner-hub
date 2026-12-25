"""My access (Spec 1.1, #82), through the HTTP API against a real PostgreSQL with the seed wedding."""

from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_people import FORBIDDEN, staff_id

from wedding_api import permissions

NEVER_BY_DEFAULT = {
    "view_costs", "record_expenses", "set_bearing_side", "view_settlement",
    "bulk_send", "approve_travel_stay", "view_id_proofs", "view_health_notes", "manage_setup", "view_developer_docs",
}


def grant(dev_db, key, permission, source="direct", scope=None):
    scope_sql = "NULL" if scope is None else f"'{scope}'"
    query(
        dev_db,
        "INSERT INTO grants (id, user_id, permission, scope, grantor_id, source) VALUES"
        f" (gen_random_uuid(), '{staff_id(key)}', '{permission}', {scope_sql}, '{staff_id('super-admin')}', '{source}')",
    )


def held_by_name(person):
    return {h["name"]: h for h in person.get("/api/my-access").json()["held"]}


def test_every_role_sees_its_role_and_each_permission_with_a_plain_english_description(make_client):
    expected = {
        "admin-1": ("admin", "Admin", "manage_households"),
        "inviter-1": ("inviter", "Inviter", "propose_households"),
        "coordinator-1": ("coordinator", "Coordinator", "view_day"),
        "super-admin": ("super_admin", "Super Admin", "view_costs"),
    }
    for key, (role, label, ability) in expected.items():
        person = make_client()
        sign_in_as(person, key)
        body = person.get("/api/my-access").json()
        assert body["role"] == role and body["role_label"] == label
        held = {h["name"]: h for h in body["held"]}
        assert ability in held
        assert held[ability]["description"] == permissions.REGISTRY[ability].description
        assert held[ability]["sources"] == ["role"]
        assert sorted(held) == body["permissions"]


def test_a_grant_shows_as_granted_and_a_grant_from_a_request_as_via_request(client, dev_db):
    sign_in_as(client, "admin-1")
    assert "view_costs" not in held_by_name(client)

    grant(dev_db, "admin-1", "view_costs")
    grant(dev_db, "admin-1", "bulk_send", source="request")
    grant(dev_db, "admin-1", "manage_households")  # also held by Role default

    held = held_by_name(client)
    assert held["view_costs"]["sources"] == ["granted"]
    assert held["bulk_send"]["sources"] == ["via_request"]
    assert held["manage_households"]["sources"] == ["role", "granted"]


def test_a_scoped_grant_shows_its_scope_and_a_revoked_grant_disappears(client, dev_db):
    sign_in_as(client, "inviter-1")
    grant(dev_db, "inviter-1", "view_id_proofs", scope='["hotel-1", "hotel-2"]')
    assert held_by_name(client)["view_id_proofs"]["scopes"] == [["hotel-1", "hotel-2"]]

    query(dev_db, f"UPDATE grants SET revoked_at = now(), revoked_by = '{staff_id('super-admin')}'")
    assert "view_id_proofs" not in held_by_name(client)


def test_the_super_admin_sees_each_roles_default_bundle(client):
    sign_in_as(client, "super-admin")

    response = client.get("/api/role-bundles")

    assert response.status_code == 200
    bundles = {b["role"]: b for b in response.json()["roles"]}
    assert list(bundles) == ["super_admin", "admin", "inviter", "coordinator"]
    assert {p["name"] for p in bundles["super_admin"]["permissions"]} == set(permissions.REGISTRY)
    assert {p["name"] for p in bundles["inviter"]["permissions"]} == {"propose_households", "send_to_circle", "fix_contacts", "edit_translations", "enter_rsvps", "record_attendance"}
    assert bundles["coordinator"]["label"] == "Coordinator"
    assert all(p["description"] for b in bundles.values() for p in b["permissions"])


def test_no_other_role_bundle_carries_a_cost_or_sensitive_permission(client):
    sign_in_as(client, "super-admin")
    bundles = {b["role"]: {p["name"] for p in b["permissions"]} for b in client.get("/api/role-bundles").json()["roles"]}

    for role in ("admin", "inviter", "coordinator"):
        assert not bundles[role] & (NEVER_BY_DEFAULT | {"manage_people"}), role
    # the list above is the whole sensitive set: every registered cost permission is in it
    assert {n for n, p in permissions.REGISTRY.items() if p.group == "Costs"} <= NEVER_BY_DEFAULT


def test_the_role_bundles_are_for_the_super_admin_only(make_client):
    for key in ("admin-1", "inviter-1", "coordinator-1"):
        person = make_client()
        sign_in_as(person, key)
        refused = person.get("/api/role-bundles")
        assert refused.status_code == 403
        assert refused.json() == FORBIDDEN


def test_signed_out_callers_get_a_bare_401_for_both_endpoints(client):
    for path in ("/api/my-access", "/api/role-bundles"):
        response = client.get(path)
        assert response.status_code == 401 and response.content == b""


def test_my_access_only_ever_describes_the_caller(make_client, dev_db):
    grant(dev_db, "admin-2", "view_costs")
    one, two = make_client(), make_client()
    sign_in_as(one, "admin-1")
    sign_in_as(two, "admin-2")

    assert "view_costs" not in held_by_name(one)
    assert "view_costs" in held_by_name(two)
    assert "scopes" not in held_by_name(one)["manage_households"]
