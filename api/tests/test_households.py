"""Households (Spec 2.1, #134): create, list, read and edit Households and pre-list their Guests,
with every change in the Household history. Through the HTTP API against a real PostgreSQL with
the seed wedding; nothing here reads or writes the tables directly."""

import logging

import pytest

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_contacts, staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
RAO = {
    "name": "Rao family, Mysuru",
    "default_side": "bride",
    "preferred_language": "kn",
    "preferred_channel": "whatsapp",
    "home_city": "Mysuru",
    "guests": [{"name": "Suresh Rao"}, {"name": "Padma Rao"}, {"name": "Anil Rao", "side": "groom"}],
}
KNOWN_HOUSEHOLD = build_cast("standard").households[0]
OTHER_HOUSEHOLD = build_cast("standard").households[1]


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


def create(person, body=RAO):
    response = person.post("/api/households", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_an_admin_adds_a_household_with_guests_who_start_on_its_side_unless_given_their_own(admin):
    made = create(admin)

    read = admin.get(f"/api/households/{made['id']}")

    assert read.status_code == 200
    household = read.json()
    assert household == made
    assert (household["name"], household["default_side"], household["preferred_language"]) == ("Rao family, Mysuru", "bride", "kn")
    assert (household["preferred_channel"], household["home_city"]) == ("whatsapp", "Mysuru")
    assert [(g["name"], g["side"], g["origin"]) for g in household["guests"]] == [  # by name
        ("Anil Rao", "groom", "staff"),
        ("Padma Rao", "bride", "staff"),
        ("Suresh Rao", "bride", "staff"),
    ]
    assert household["contacts"] == []
    assert household["warnings"] == ["unreachable_on_preferred_channel"]  # WhatsApp chosen, no phone yet (#136)


def test_preferred_language_defaults_to_english_and_channel_and_city_are_optional(admin):
    made = create(admin, {"name": "Iyer household", "default_side": "groom"})

    assert (made["preferred_language"], made["preferred_channel"], made["home_city"], made["guests"]) == ("en", None, None, [])


def names(listing):
    return [h["name"] for h in listing.json()["households"]]


def test_the_list_shows_each_household_with_guest_count_side_mix_channel_and_language(admin):
    made = create(admin)

    listing = admin.get("/api/households", params={"q": "rao family, mysuru"})

    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["households"] == [
        {
            "id": made["id"], "name": "Rao family, Mysuru", "default_side": "bride", "preferred_language": "kn",
            "preferred_channel": "whatsapp", "home_city": "Mysuru", "guest_count": 3,
            "proposer": {"id": str(staff_id("admin-1")), "name": "Arvind Seedwell"},  # Spec 2.2: created means accepted under the creator
            "sides": {"bride": 2, "groom": 1}, "warnings": ["unreachable_on_preferred_channel"], "bouncing_email": False,
            "invitation_status": {"status": "not_sent", "mode": None},  # Spec 4.4: shown to Send to Circle holders
        }
    ]


def test_the_list_holds_the_seed_cast_and_pages_through_it(admin):
    everyone = admin.get("/api/households", params={"limit": 200}).json()
    first = admin.get("/api/households", params={"limit": 10}).json()
    second = admin.get("/api/households", params={"limit": 10, "offset": 10}).json()

    assert everyone["total"] == len(build_cast("standard").households)
    assert [h["id"] for h in first["households"] + second["households"]] == [h["id"] for h in everyone["households"][:20]]
    assert {h["id"] for h in everyone["households"]} == {str(h.id) for h in build_cast("standard").households}


def test_search_finds_a_household_by_a_guests_name_in_any_case(admin):
    create(admin)

    assert names(admin.get("/api/households", params={"q": "PADMA rao"})) == ["Rao family, Mysuru"]
    assert names(admin.get("/api/households", params={"q": "nobody-called-this"})) == []
    assert names(admin.get("/api/households", params={"q": "%"})) == []  # a wildcard is just a character


def test_filters_by_side_and_language(admin):
    create(admin)  # Bride's Side default, one Groom's Side Guest, Kannada
    create(admin, {"name": "Zed family", "default_side": "groom", "preferred_language": "hi", "guests": [{"name": "Zed One"}]})

    def found(**params):
        return names(admin.get("/api/households", params={"q": "family", "limit": 200, **params}))

    assert "Rao family, Mysuru" in found(side="groom")  # its Groom's Side Guest
    assert "Zed family" not in found(side="bride")
    assert "Zed family" in found(side="groom", language="hi")
    assert "Rao family, Mysuru" not in found(language="hi")


def test_bad_filters_are_refused_with_a_code_and_no_echo(admin):
    refused = admin.get("/api/households", params={"side": "uncle-side", "language": "fr"})

    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_request", "fields": {"side": "invalid_side", "language": "invalid_language"}}


# --- editing, Guests and the Household history ----------------------------------------------------


def history(person, household_id):
    response = person.get(f"/api/households/{household_id}/history")
    assert response.status_code == 200
    return response.json()["entries"]


def test_an_admin_edits_a_household_and_changing_the_default_side_leaves_its_guests_alone(admin):
    made = create(admin)

    changed = admin.patch(
        f"/api/households/{made['id']}",
        json={"name": "Rao family (Mysuru)", "default_side": "groom", "preferred_channel": None, "home_city": " ", "how": "phone"},
    )

    assert changed.status_code == 200
    household = admin.get(f"/api/households/{made['id']}").json()
    assert (household["name"], household["default_side"], household["preferred_channel"], household["home_city"]) == (
        "Rao family (Mysuru)", "groom", None, None,
    )
    assert sorted(g["side"] for g in household["guests"]) == ["bride", "bride", "groom"]
    added = admin.post(f"/api/households/{made['id']}/guests", json={"name": "New Rao"})
    assert added.status_code == 201
    assert [g["side"] for g in added.json()["guests"] if g["name"] == "New Rao"] == ["groom"]  # the new default


def test_every_change_is_one_history_entry_with_who_how_and_old_and_new_values(admin):
    made = create(admin)
    assert len(history(admin, made["id"])) == 4  # the Household and its three Guests

    admin.patch(f"/api/households/{made['id']}", json={"default_side": "groom", "how": "phone"})
    admin.patch(f"/api/households/{made['id']}", json={"default_side": "groom"})  # no change, no entry
    padma = next(g for g in made["guests"] if g["name"] == "Padma Rao")
    admin.patch(f"/api/households/{made['id']}/guests/{padma['id']}", json={"side": "groom", "how": "in_person"})

    entries = history(admin, made["id"])
    assert len(entries) == 6
    newest, side_change = entries[0], entries[1]
    assert (newest["action"], newest["how"], newest["guest_id"]) == ("guest_changed", "in_person", padma["id"])
    assert newest["changes"] == {"side": {"old": "bride", "new": "groom"}}
    assert newest["actor"]["name"] == "Arvind Seedwell"
    assert (side_change["action"], side_change["how"]) == ("household_changed", "phone")
    assert side_change["changes"] == {"default_side": {"old": "bride", "new": "groom"}}
    assert entries[-1]["action"] == "household_created"
    assert entries[-1]["changes"]["name"] == {"old": None, "new": "Rao family, Mysuru"}


def test_a_seeded_household_has_its_history_from_the_familys_list(admin):
    entries = history(admin, KNOWN_HOUSEHOLD.id)

    assert entries[-1]["action"] == "household_created"
    assert {e["how"] for e in entries if e["action"] != "invitation_added"} == {"family_list"}  # seed Invitations (Spec 3.3) are made in the app
    assert len([e for e in entries if e["action"] == "guest_added"]) == len(KNOWN_HOUSEHOLD.guests)


def test_the_super_admin_manages_households_too(make_client):
    boss = make_client()
    sign_in_as(boss, "super-admin")

    made = create(boss)

    assert history(boss, made["id"])[0]["actor"]["name"] == "Meera Seedwell"


def test_invalid_input_is_refused_per_field_without_echoing_and_nothing_is_written(admin):
    before = admin.get("/api/households", params={"limit": 200}).json()

    bad = admin.post(
        "/api/households",
        json={
            "name": "   ", "default_side": "Secret Side Value", "preferred_language": "fr", "preferred_channel": "pigeon",
            "home_city": "x" * 101, "how": "telepathy", "guests": [{"name": "Fine"}, {"name": "", "side": "aunty"}],
        },
    )

    assert bad.status_code == 422
    assert bad.json() == {
        "error": "invalid_request",
        "fields": {
            "name": "required", "default_side": "invalid_side", "preferred_language": "invalid_language",
            "preferred_channel": "invalid_channel", "home_city": "too_long", "how": "invalid_how",
            "guests.1.name": "required", "guests.1.side": "invalid_side",
        },
    }
    assert "Secret Side Value" not in bad.text and "pigeon" not in bad.text
    assert admin.get("/api/households", params={"limit": 200}).json() == before
    assert admin.post("/api/households", json=["not", "an", "object"]).status_code == 422
    assert admin.post("/api/households", json={"name": "N" * 201, "default_side": "bride"}).json()["fields"] == {"name": "too_long"}


def test_an_edit_with_nothing_in_it_or_a_bad_value_changes_nothing(admin):
    made = create(admin)

    empty = admin.patch(f"/api/households/{made['id']}", json={})
    bad = admin.patch(f"/api/households/{made['id']}", json={"name": "Fine name", "preferred_language": "Klingon"})
    bad_guest = admin.post(f"/api/households/{made['id']}/guests", json={"name": " "})

    assert (empty.status_code, empty.json()["fields"]) == (422, {"body": "nothing_to_change"})
    assert (bad.status_code, bad.json()["fields"]) == (422, {"preferred_language": "invalid_language"})
    assert (bad_guest.status_code, bad_guest.json()["fields"]) == (422, {"name": "required"})
    assert admin.get(f"/api/households/{made['id']}").json() == made
    assert len(history(admin, made["id"])) == 4


# --- Home location (builder, 2026-12-20) -----------------------------------------------------------


def test_a_home_location_is_taken_from_a_pasted_maps_link_on_create_and_shown_as_a_pin(admin):
    made = create(admin, {**RAO, "home_location": "https://www.google.com/maps/@12.3051,76.6551,15z"})

    assert made["home_location"] == {"lat": 12.3051, "lng": 76.6551}
    assert admin.get(f"/api/households/{made['id']}").json()["home_location"] == {"lat": 12.3051, "lng": 76.6551}
    assert history(admin, made["id"])[-1]["changes"]["home_location"] == {"old": None, "new": {"lat": 12.3051, "lng": 76.6551}}


def test_a_household_has_no_home_location_until_one_is_given(admin):
    assert create(admin)["home_location"] is None


def test_a_home_location_is_set_changed_and_cleared_by_an_edit_each_in_the_history(admin):
    made = create(admin)

    first = admin.patch(f"/api/households/{made['id']}", json={"home_location": "12.3051, 76.6551", "how": "phone"})
    moved = admin.patch(f"/api/households/{made['id']}", json={"home_location": {"lat": 12.31, "lng": 76.65}})
    same = admin.patch(f"/api/households/{made['id']}", json={"home_location": "12.31,76.65"})  # no change, no entry
    cleared = admin.patch(f"/api/households/{made['id']}", json={"home_location": None})

    assert [r.status_code for r in (first, moved, same, cleared)] == [200] * 4
    assert (first.json()["home_location"], moved.json()["home_location"], cleared.json()["home_location"]) == (
        {"lat": 12.3051, "lng": 76.6551}, {"lat": 12.31, "lng": 76.65}, None,
    )
    changes = [e["changes"] for e in history(admin, made["id"]) if e["action"] == "household_changed"]
    assert changes == [
        {"home_location": {"old": {"lat": 12.31, "lng": 76.65}, "new": None}},
        {"home_location": {"old": {"lat": 12.3051, "lng": 76.6551}, "new": {"lat": 12.31, "lng": 76.65}}},
        {"home_location": {"old": None, "new": {"lat": 12.3051, "lng": 76.6551}}},
    ]
    assert admin.patch(f"/api/households/{made['id']}", json={"home_location": "  "}).json()["home_location"] is None


@pytest.mark.parametrize(
    ("pasted", "code"),
    [
        ("https://maps.app.goo.gl/SecretShort1", "maps_short_link"),
        ("https://www.google.com/maps/place/Secret+Place", "invalid_location"),
        ("95.5, 76.6551", "location_out_of_range"),
        (12.3, "invalid_location"),
    ],
)
def test_a_home_location_without_coordinates_is_refused_with_a_code_and_no_echo(admin, pasted, code):
    made = create(admin)

    on_create = admin.post("/api/households", json={**RAO, "home_location": pasted})
    on_edit = admin.patch(f"/api/households/{made['id']}", json={"home_location": pasted})

    for refused in (on_create, on_edit):
        assert (refused.status_code, refused.json()) == (422, {"error": "invalid_request", "fields": {"home_location": code}})
        assert "Secret" not in refused.text and "95.5" not in refused.text
    assert admin.get(f"/api/households/{made['id']}").json() == made


# --- who may: refusals and cross-Household access -------------------------------------------------

KNOWN_GUEST_ID = str(next(g.id for g in KNOWN_HOUSEHOLD.guests if g.key == KNOWN_SEED_GUEST["key"]))
OTHER_GUEST_ID = str(OTHER_HOUSEHOLD.guests[0].id)
KNOWN_PHONE_ID = str(next(c.id for c in household_contacts(build_cast("standard"))[KNOWN_HOUSEHOLD.key] if c.kind == "phone"))


def every_endpoint(household_id=KNOWN_HOUSEHOLD.id, guest_id=KNOWN_GUEST_ID, contact_id=KNOWN_PHONE_ID):
    """(method, path, body) for every Households route, aimed at one Household, Guest and Contact."""
    base = f"/api/households/{household_id}"
    return [
        ("POST", "/api/households", RAO),
        ("GET", "/api/households?q=testwani", None),
        ("GET", "/api/households?over_cap=true", None),
        ("GET", base, None),
        ("PATCH", base, {"name": "Changed by someone"}),
        ("POST", f"{base}/guests", {"name": "Sneaked In"}),
        ("PATCH", f"{base}/guests/{guest_id}", {"name": "Renamed by someone"}),
        ("GET", f"{base}/history", None),
        ("POST", f"{base}/contacts", {"kind": "phone", "value": "9845012345"}),
        ("PATCH", f"{base}/contacts/{contact_id}", {"value": "9845012346"}),
        ("POST", f"{base}/contacts/{contact_id}/remove", {}),
        ("POST", f"{base}/guests/{guest_id}/remove", {}),
        ("POST", f"{base}/remove", {}),  # last: it closes the Household to writes
    ]


def call(person, method, path, body):
    return person.request(method, path, json=body) if body is not None else person.request(method, path)


def known_household_as_admin(make_client):
    admin = make_client()
    sign_in_as(admin, "admin-1")
    return admin.get(f"/api/households/{KNOWN_HOUSEHOLD.id}").json(), history(admin, KNOWN_HOUSEHOLD.id)


def test_inviters_and_coordinators_are_refused_every_households_endpoint_and_get_no_data(make_client):
    before = known_household_as_admin(make_client)
    for key in ("inviter-1", "coordinator-1"):
        person = make_client()
        sign_in_as(person, key)
        for method, path, body in every_endpoint():
            response = call(person, method, path, body)
            assert (response.status_code, response.json()) == (403, FORBIDDEN), (key, method, path)
    assert known_household_as_admin(make_client) == before


def test_a_signed_out_caller_gets_a_bare_401_from_every_households_endpoint(client, make_client):
    for method, path, body in every_endpoint():
        response = call(client, method, path, body)
        assert (response.status_code, response.content) == (401, b""), (method, path)
    assert known_household_as_admin(make_client)[0]["name"] == "Testwani family, Bengaluru"


def test_a_deactivated_admins_session_is_refused_on_the_next_request(admin, dev_db):
    from conftest import query

    assert admin.get("/api/households").status_code == 200
    query(dev_db, "UPDATE users SET active = false WHERE email = 'admin-1@seed.invalid'")
    assert admin.get("/api/households").status_code == 401


def test_another_households_guest_through_this_households_path_is_not_found_and_unchanged(admin):
    before_other = admin.get(f"/api/households/{OTHER_HOUSEHOLD.id}").json()
    before_known = admin.get(f"/api/households/{KNOWN_HOUSEHOLD.id}").json()

    through_known = admin.patch(f"/api/households/{KNOWN_HOUSEHOLD.id}/guests/{OTHER_GUEST_ID}", json={"name": "Moved"})

    assert (through_known.status_code, through_known.json()) == (404, {"error": "not_found"})
    assert admin.get(f"/api/households/{OTHER_HOUSEHOLD.id}").json() == before_other
    assert admin.get(f"/api/households/{KNOWN_HOUSEHOLD.id}").json() == before_known


def test_unknown_or_malformed_ids_are_not_found_for_every_household_path(admin):
    for household_id, guest_id, contact_id in (
        ("00000000-0000-0000-0000-000000000000", KNOWN_GUEST_ID, KNOWN_PHONE_ID), ("not-a-uuid", "nor-this", "nor-that"),
    ):
        for method, path, body in every_endpoint(household_id, guest_id, contact_id)[3:]:
            response = call(admin, method, path, body)
            assert (response.status_code, response.json()) == (404, {"error": "not_found"}), (method, path)
    bad_guest = admin.patch(f"/api/households/{KNOWN_HOUSEHOLD.id}/guests/not-a-uuid", json={"name": "X"})
    assert bad_guest.status_code == 404
    for method, path in (("PATCH", "contacts/not-a-uuid"), ("POST", "contacts/not-a-uuid/remove"), ("POST", f"contacts/{KNOWN_GUEST_ID}/remove")):
        response = admin.request(method, f"/api/households/{KNOWN_HOUSEHOLD.id}/{path}", json={"apps": []})
        assert (response.status_code, response.json()) == (404, {"error": "not_found"}), path


def test_the_route_inventory_shows_every_households_route_needs_manage_households(dev_db):
    from wedding_api.app import create_app
    from wedding_api.route_policy import _flat_routes, undeclared_routes

    app = create_app()
    assert undeclared_routes(app) == []
    needs = {
        (method, route.path): [d.call.required_permission for d in route.dependant.dependencies if hasattr(d.call, "required_permission")]
        for route in _flat_routes(app.routes)
        if getattr(route, "path", "").startswith("/api/households") and "invitation" not in route.path  # Spec 3.3's and 4.4's own
        and "/rsvp" not in route.path  # Spec 4.3: Record Attendance or Enter RSVPs
        and not route.path.endswith("/dispatches")  # Spec 4.4: Send to Circle
        for method in route.methods
    }
    assert len(needs) == 17  # Spec 2.1's twelve, the Contact correction record (#130) and four link routes (#205)
    assert all(found == ["manage_households"] for found in needs.values()), needs


# --- logs (ADR-021) -------------------------------------------------------------------------------


def test_the_known_seed_guests_details_never_reach_a_log_line_whatever_is_called(admin, caplog):
    caplog.set_level(logging.DEBUG)
    known = KNOWN_HOUSEHOLD.id
    admin.get("/api/households", params={"q": KNOWN_SEED_GUEST["name"]})
    admin.get(f"/api/households/{known}")
    admin.patch(f"/api/households/{known}", json={"name": "Testwani family, Bengaluru (edited)", "how": "phone"})
    admin.patch(f"/api/households/{known}", json={"home_location": "https://www.google.com/maps/@12.987654,77.612345,15z"})
    admin.patch(f"/api/households/{known}", json={"home_location": "https://maps.app.goo.gl/LognotShort"})  # refused
    admin.patch(f"/api/households/{known}/guests/{KNOWN_GUEST_ID}", json={"name": KNOWN_SEED_GUEST["name"] + " Jr"})
    admin.post(f"/api/households/{known}/guests", json={"name": "Lognot Visible"})
    admin.post(f"/api/households/{known}/guests", json={"name": KNOWN_SEED_GUEST["address"] * 9})  # too long: refused
    admin.get(f"/api/households/{known}/history")
    admin.get("/api/households", params={"q": KNOWN_SEED_GUEST["phone"]})
    admin.get("/api/households", params={"q": KNOWN_SEED_GUEST["email"]})
    admin.post(f"/api/households/{known}/contacts", json={"kind": "phone", "value": KNOWN_SEED_GUEST["phone"]})  # already linked
    admin.post(f"/api/households/{known}/contacts", json={"kind": "phone", "value": KNOWN_SEED_GUEST["address"]})  # invalid
    added = admin.post(f"/api/households/{known}/contacts", json={"kind": "postal", "address_lines": "77 Lognot Road", "city": "Lognotpur", "postal_code": "560077"})
    postal_id = added.json()["contact"]["id"]
    abroad = admin.post(
        f"/api/households/{known}/contacts",
        json={"kind": "postal", "address_lines": "9 Lognot Mews", "city": "Lognotham", "postal_code": "LN9 7QZ", "country": "GB"},
    )
    assert abroad.status_code == 201
    admin.post(f"/api/households/{known}/contacts", json={"kind": "postal", "address_lines": "1 Road", "city": "C", "postal_code": "LN9#7QZ", "country": "GB"})
    admin.patch(f"/api/households/{known}/contacts/{postal_id}", json={"address_lines": KNOWN_SEED_GUEST["address"]})
    admin.patch(f"/api/households/{known}/contacts/{KNOWN_PHONE_ID}", json={"value": "+91 90000 00077"})
    known_email = next(c["id"] for c in admin.get(f"/api/households/{known}").json()["contacts"] if c["kind"] == "email")
    admin.post(f"/api/households/{known}/contacts/{known_email}/remove", json={})
    admin.post(f"/api/households/{known}/remove", json={})
    admin.post("/api/households", json={**RAO, "name": "Testwani second home", "guests": [{"name": KNOWN_SEED_GUEST["name"]}],
                                        "home_location": "-33.856784, 151.213108"})

    # Every server-side line. The test client's own httpx lines are left out: they echo the request
    # URL, which the served API never logs (uvicorn runs with --no-access-log).
    lines = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "household changed" in lines and "guest added" in lines and "contact changed" in lines  # the routes did log
    assert "contact added" in lines and "contact removed" in lines and "household removed" in lines
    secrets = ("Testwani", "Lognot", "Suresh", "+919000000001", "9000000001", "90000 00001", "+919000000077", "560077",
               "LN9 7QZ", "LN9#7QZ", "12.987654", "77.612345", "LognotShort", "33.856784", "151.213108")
    for secret in (*(KNOWN_SEED_GUEST[k] for k in ("name", "email", "phone", "address")), *secrets):
        assert secret not in lines, secret
