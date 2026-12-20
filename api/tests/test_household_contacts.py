"""Contacts on a Household (Spec 2.1, #136), and removing a Household: add, correct and remove
phone, email and postal Contacts; shared Contacts; the Preferred Channel warning and the
"can't be reached" filter; search by phone and email; the Household history. Through the HTTP API
against a real PostgreSQL with the seed wedding."""

import pytest

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api.seed_data import build_cast

KNOWN_HOUSEHOLD = build_cast("standard").households[0]
OTHER_HOUSEHOLD = build_cast("standard").households[1]


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


def create(person, name="Rao family, Mysuru", **fields):
    body = {"name": name, "default_side": "bride", "guests": [{"name": "Suresh Rao"}, {"name": "Padma Rao"}], **fields}
    response = person.post("/api/households", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def add(person, household, expect=201, **body):
    response = person.post(f"/api/households/{household['id']}/contacts", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def read(person, household):
    response = person.get(f"/api/households/{household['id']}")
    assert response.status_code == 200
    return response.json()


def history(person, household):
    return person.get(f"/api/households/{household['id']}/history").json()["entries"]


def listed(person, **params):
    return [h["name"] for h in person.get("/api/households", params={"limit": 200, **params}).json()["households"]]


# --- adding Contacts ----------------------------------------------------------------------------


def test_an_admin_adds_a_phone_an_email_and_a_postal_address(admin):
    rao = create(admin)
    suresh = next(g for g in rao["guests"] if g["name"] == "Suresh Rao")

    add(admin, rao, kind="phone", value="98450 12345", owner_guest_id=suresh["id"])
    add(admin, rao, kind="phone", value="080-2345-6789", apps=["signal", "telegram"], how="phone")
    add(admin, rao, kind="email", value="  Ravi.Rao@Example.COM ")
    made = add(admin, rao, kind="postal", address_lines="12 Temple Road,\nChamundipuram", city="Mysuru", postal_code="570 004")

    assert made["contact"]["kind"] == "postal" and made["contact"]["shared_with"] == []
    contacts = read(admin, rao)["contacts"]
    assert [(c["kind"], c["value"], c["apps"], c["owner_guest_id"]) for c in contacts] == [
        ("phone", "+918023456789", ["signal", "telegram"], None),
        ("phone", "+919845012345", ["whatsapp"], suresh["id"]),  # WhatsApp ticked by default
        ("email", "ravi.rao@example.com", [], None),
        ("postal", None, [], None),
    ]
    postal = contacts[-1]
    assert (postal["address_lines"], postal["city"], postal["postal_code"], postal["country"]) == ("12 Temple Road,\nChamundipuram", "Mysuru", "570004", "IN")
    assert all(c["shared_with"] == [] for c in contacts)


def test_a_postal_address_abroad_has_its_country_and_its_own_postal_code(admin):
    rao = create(admin)

    london = add(admin, rao, kind="postal", address_lines="9 Invented Mews", city="London", postal_code=" sw1a 1aa", country="gb")
    dubai = add(admin, rao, kind="postal", address_lines="Villa 4, Invented Street", city="Dubai", country="AE")

    assert {k: london["contact"][k] for k in ("city", "postal_code", "country")} == {"city": "London", "postal_code": "SW1A 1AA", "country": "GB"}
    assert (dubai["contact"]["postal_code"], dubai["contact"]["country"]) == (None, "AE")  # no postal code there
    added = history(admin, rao)[0]
    assert (added["changes"]["country"], added["changes"]["postal_code"]) == ({"old": None, "new": "AE"}, {"old": None, "new": None})


def test_a_postal_address_moves_abroad_by_correcting_its_country_and_postal_code(admin):
    rao = create(admin)
    postal = add(admin, rao, kind="postal", address_lines="12 Temple Rd", city="Mysuru", postal_code="570004")["contact"]

    still_india = admin.patch(f"/api/households/{rao['id']}/contacts/{postal['id']}", json={"postal_code": "94105"})
    moved = admin.patch(
        f"/api/households/{rao['id']}/contacts/{postal['id']}", json={"city": "San Francisco", "postal_code": "94105", "country": "US"}
    )

    assert (still_india.status_code, still_india.json()["fields"]) == (422, {"postal_code": "invalid_pin"})  # India needs a PIN
    assert moved.status_code == 200
    shown = next(c for c in moved.json()["contacts"] if c["kind"] == "postal")
    assert (shown["address_lines"], shown["city"], shown["postal_code"], shown["country"]) == ("12 Temple Rd", "San Francisco", "94105", "US")
    assert history(admin, rao)[0]["changes"]["country"] == {"old": "IN", "new": "US"}
    assert history(admin, rao)[0]["changes"]["postal_code"] == {"old": "570004", "new": "94105"}


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        ({"postal_code": "SECRET#CODE", "country": "GB"}, {"postal_code": "invalid_postal_code"}),
        ({"postal_code": "SECRETCODE123", "country": "GB"}, {"postal_code": "invalid_postal_code"}),
        ({"postal_code": "SECRET", "country": "UK"}, {"country": "invalid_country"}),
        ({"postal_code": "SECRET"}, {"postal_code": "invalid_pin"}),  # India by default
    ],
)
def test_a_bad_postal_code_or_country_is_refused_without_echo(admin, body, fields):
    rao = create(admin)

    refused = admin.post(f"/api/households/{rao['id']}/contacts", json={"kind": "postal", "address_lines": "1 Road", "city": "C", **body})

    assert (refused.status_code, refused.json()) == (422, {"error": "invalid_request", "fields": fields})
    assert "SECRET" not in refused.text
    assert read(admin, rao)["contacts"] == []


def test_the_same_number_typed_five_ways_is_one_contact(admin):
    spellings = ["9845012345", "098450 12345", "+91 98450-12345", "91 98450 12345", "(+91) 98450.12345"]
    households = [create(admin, f"Spelling family {n}") for n in range(5)]

    added = [add(admin, h, kind="phone", value=v)["contact"] for h, v in zip(households, spellings, strict=True)]

    assert {c["id"] for c in added} == {added[0]["id"]}
    assert {c["value"] for c in added} == {"+919845012345"}
    assert len(added[-1]["shared_with"]) == 4
    again = admin.post(f"/api/households/{households[0]['id']}/contacts", json={"kind": "phone", "value": "+919845012345"})
    assert (again.status_code, again.json()) == (409, {"error": "already_linked"})


def test_emails_are_one_contact_whatever_their_capitals(admin):
    first, second = create(admin, "Email family one"), create(admin, "Email family two")

    one = add(admin, first, kind="email", value="Ravi@Example.com")["contact"]
    two = add(admin, second, kind="email", value="ravi@example.com")["contact"]

    assert one["id"] == two["id"] and two["value"] == "ravi@example.com"


def test_a_foreign_number_needs_its_country_code(admin):
    rao = create(admin)

    refused = admin.post(f"/api/households/{rao['id']}/contacts", json={"kind": "phone", "value": "020 7946 0958 44"})
    accepted = add(admin, rao, kind="phone", value="+44 20 7946 0958")

    assert (refused.status_code, refused.json()) == (422, {"error": "invalid_request", "fields": {"value": "invalid_phone"}})
    assert accepted["contact"]["value"] == "+442079460958"


def test_invalid_contacts_are_refused_per_field_without_echo_and_nothing_is_written(admin):
    rao = create(admin)
    other = create(admin, "Other family")
    cases = [
        ({"kind": "phone", "value": "call 555-SECRET"}, {"value": "invalid_phone"}),
        ({"kind": "email", "value": "secret-at-example"}, {"value": "invalid_email"}),
        ({"kind": "postal", "address_lines": " ", "city": "Mysuru", "postal_code": "SECRET"}, {"address_lines": "required", "postal_code": "invalid_pin"}),
        ({"kind": "fax", "value": "123"}, {"kind": "invalid_kind"}),
        ({"kind": "phone", "value": "9845012345", "apps": ["sms"]}, {"apps": "invalid_apps"}),
        ({"kind": "email", "value": "a@example.com", "apps": ["whatsapp"]}, {"apps": "invalid_apps"}),
        ({"kind": "phone", "value": "9845012345", "owner_guest_id": other["guests"][0]["id"]}, {"owner_guest_id": "invalid_owner"}),
        ({"kind": "phone", "value": "9845012345", "how": "pigeon"}, {"how": "invalid_how"}),
    ]
    for body, fields in cases:
        response = admin.post(f"/api/households/{rao['id']}/contacts", json=body)
        assert (response.status_code, response.json()) == (422, {"error": "invalid_request", "fields": fields}), body
        assert "SECRET" not in response.text and "secret" not in response.text
    assert read(admin, rao)["contacts"] == []
    assert len(history(admin, rao)) == 3


# --- shared Contacts ----------------------------------------------------------------------------


def test_a_shared_contact_reports_the_other_households_and_correcting_it_here_leaves_them_alone(admin):
    parents, son = create(admin, "Rao parents, Mysuru"), create(admin, "Rao son, Bengaluru")
    first = add(admin, parents, kind="phone", value="9845012345")["contact"]

    linked = add(admin, son, kind="phone", value="+91 98450 12345")

    assert linked["contact"]["id"] == first["id"]
    assert linked["contact"]["shared_with"] == [{"id": parents["id"], "name": "Rao parents, Mysuru"}]
    assert read(admin, parents)["contacts"][0]["shared_with"] == [{"id": son["id"], "name": "Rao son, Bengaluru"}]

    corrected = admin.patch(f"/api/households/{son['id']}/contacts/{first['id']}", json={"value": "98450 12346", "how": "phone"})

    assert corrected.status_code == 200
    son_contacts = corrected.json()["contacts"]
    assert [(c["value"], c["shared_with"]) for c in son_contacts] == [("+919845012346", [])]
    assert son_contacts[0]["id"] != first["id"]
    assert [(c["id"], c["value"], c["shared_with"]) for c in read(admin, parents)["contacts"]] == [(first["id"], "+919845012345", [])]


def test_correcting_to_a_value_another_household_has_links_that_contact(admin):
    one, two = create(admin, "Family one"), create(admin, "Family two")
    theirs = add(admin, one, kind="email", value="shared@example.com")["contact"]
    mine = add(admin, two, kind="email", value="typo@exmaple.com")["contact"]

    corrected = admin.patch(f"/api/households/{two['id']}/contacts/{mine['id']}", json={"value": "SHARED@example.com"})

    assert [(c["id"], c["shared_with"]) for c in corrected.json()["contacts"]] == [(theirs["id"], [{"id": one["id"], "name": "Family one"}])]


def test_correcting_to_a_value_already_linked_here_is_refused(admin):
    rao = create(admin)
    add(admin, rao, kind="phone", value="9845012345")
    second = add(admin, rao, kind="phone", value="9845012399")["contact"]

    clash = admin.patch(f"/api/households/{rao['id']}/contacts/{second['id']}", json={"value": "09845012345"})

    assert (clash.status_code, clash.json()) == (409, {"error": "already_linked"})
    assert len(read(admin, rao)["contacts"]) == 2


def test_apps_owner_and_postal_fields_can_be_changed(admin):
    rao = create(admin)
    padma = next(g for g in rao["guests"] if g["name"] == "Padma Rao")
    phone = add(admin, rao, kind="phone", value="9845012345")["contact"]
    postal = add(admin, rao, kind="postal", address_lines="12 Temple Rd", city="Mysuru", postal_code="570004")["contact"]

    admin.patch(f"/api/households/{rao['id']}/contacts/{phone['id']}", json={"apps": ["signal"], "owner_guest_id": padma["id"]})
    moved = admin.patch(f"/api/households/{rao['id']}/contacts/{postal['id']}", json={"postal_code": "570005"}).json()

    contacts = {c["kind"]: c for c in moved["contacts"]}
    assert (contacts["phone"]["apps"], contacts["phone"]["owner_guest_id"]) == (["signal"], padma["id"])
    assert (contacts["postal"]["address_lines"], contacts["postal"]["postal_code"]) == ("12 Temple Rd", "570005")
    back = admin.patch(f"/api/households/{rao['id']}/contacts/{phone['id']}", json={"owner_guest_id": None}).json()
    assert next(c for c in back["contacts"] if c["kind"] == "phone")["owner_guest_id"] is None
    nothing = admin.patch(f"/api/households/{rao['id']}/contacts/{phone['id']}", json={})
    assert (nothing.status_code, nothing.json()["fields"]) == (422, {"body": "nothing_to_change"})


def test_removing_a_contact_unlinks_it_here_only(admin):
    one, two = create(admin, "Family one"), create(admin, "Family two")
    shared = add(admin, one, kind="phone", value="9845012345")["contact"]
    add(admin, two, kind="phone", value="9845012345")

    removed = admin.post(f"/api/households/{one['id']}/contacts/{shared['id']}/remove", json={"how": "phone"})

    assert removed.status_code == 200 and removed.json()["contacts"] == []
    assert [(c["id"], c["shared_with"]) for c in read(admin, two)["contacts"]] == [(shared["id"], [])]
    again = admin.post(f"/api/households/{one['id']}/contacts/{shared['id']}/remove")
    assert (again.status_code, again.json()) == (404, {"error": "not_found"})
    assert add(admin, one, kind="phone", value="9845012345")["contact"]["id"] == shared["id"]  # can be linked again


def test_the_contact_lookup_shows_in_search_by_phone_any_format_and_email_any_case(admin):
    rao = create(admin, "Lookup family")
    add(admin, rao, kind="phone", value="9845054321")
    add(admin, rao, kind="email", value="lookup@example.com")

    for q in ("+91 98450 54321", "09845054321", "98450-54321", "54321", "LookUp@Example.com"):
        assert listed(admin, q=q) == ["Lookup family"], q
    assert listed(admin, q="9845099999") == []


# --- the Preferred Channel warning --------------------------------------------------------------


def warnings(person, household):
    return read(person, household)["warnings"]


@pytest.mark.parametrize(
    ("channel", "contact"),
    [
        ("whatsapp", {"kind": "phone", "value": "9845012345"}),
        ("signal", {"kind": "phone", "value": "9845012345", "apps": ["signal"]}),
        ("telegram", {"kind": "phone", "value": "9845012345", "apps": ["telegram", "whatsapp"]}),
        ("email", {"kind": "email", "value": "a@example.com"}),
        ("post", {"kind": "postal", "address_lines": "1 Road", "city": "Mysuru", "postal_code": "570004"}),
    ],
)
def test_the_unreachable_warning_appears_and_clears_with_a_matching_contact(admin, channel, contact):
    rao = create(admin, f"Unreachable {channel} family", preferred_channel=channel)
    assert warnings(admin, rao) == ["unreachable_on_preferred_channel"]
    assert listed(admin, q=f"Unreachable {channel}", unreachable="true") == [f"Unreachable {channel} family"]

    added = add(admin, rao, **contact)

    assert added["warnings"] == [] and warnings(admin, rao) == []
    assert listed(admin, q=f"Unreachable {channel}", unreachable="true") == []
    row = admin.get("/api/households", params={"q": f"Unreachable {channel}"}).json()["households"][0]
    assert row["warnings"] == []
    admin.post(f"/api/households/{rao['id']}/contacts/{added['contact']['id']}/remove")
    assert warnings(admin, rao) == ["unreachable_on_preferred_channel"]


def test_a_phone_without_the_chosen_app_still_warns_and_hand_delivery_or_no_channel_never_warns(admin):
    signal_only = create(admin, "Signal family", preferred_channel="signal")
    add(admin, signal_only, kind="phone", value="9845012345")  # WhatsApp only
    hand = create(admin, "Hand family", preferred_channel="hand_delivery")
    none = create(admin, "No channel family")

    assert warnings(admin, signal_only) == ["unreachable_on_preferred_channel"]
    assert warnings(admin, hand) == [] and warnings(admin, none) == []
    assert "Signal family" in listed(admin, unreachable="true")
    assert "Hand family" not in listed(admin, unreachable="true")
    assert admin.get("/api/households", params={"unreachable": "maybe"}).status_code == 422


def test_changing_the_preferred_channel_moves_the_warning(admin):
    rao = create(admin, preferred_channel="email")
    add(admin, rao, kind="email", value="rao@example.com")
    assert warnings(admin, rao) == []

    changed = admin.patch(f"/api/households/{rao['id']}", json={"preferred_channel": "post"})

    assert changed.json()["warnings"] == ["unreachable_on_preferred_channel"]


# --- the Household history ----------------------------------------------------------------------


def test_every_contact_change_is_one_history_entry(admin):
    rao = create(admin)
    phone = add(admin, rao, kind="phone", value="9845012345", how="phone")["contact"]
    admin.patch(f"/api/households/{rao['id']}/contacts/{phone['id']}", json={"value": "9845012346", "how": "in_person"})
    new_id = read(admin, rao)["contacts"][0]["id"]
    admin.patch(f"/api/households/{rao['id']}/contacts/{new_id}", json={"apps": ["whatsapp"]})  # no change, no entry
    admin.post(f"/api/households/{rao['id']}/contacts/{new_id}/remove", json={"how": "family_list"})

    entries = history(admin, rao)[:3]

    assert [(e["action"], e["how"], e["contact_id"]) for e in entries] == [
        ("contact_removed", "family_list", new_id),
        ("contact_corrected", "in_person", new_id),
        ("contact_added", "phone", phone["id"]),
    ]
    assert entries[2]["changes"] == {
        "kind": {"old": None, "new": "phone"}, "value": {"old": None, "new": "+919845012345"},
        "apps": {"old": None, "new": ["whatsapp"]}, "owner_guest_id": {"old": None, "new": None},
    }
    assert entries[1]["changes"]["value"] == {"old": "+919845012345", "new": "+919845012346"}
    assert entries[1]["changes"]["contact_id"] == {"old": phone["id"], "new": new_id}
    assert entries[0]["changes"] == {"value": {"old": "+919845012346", "new": None}}
    assert entries[0]["actor"]["name"] == "Arvind Seedwell"
    assert len(history(admin, rao)) == 6


# --- removing a Household -----------------------------------------------------------------------


def test_removing_a_household_hides_it_keeps_its_history_and_refuses_writes(admin):
    rao = create(admin, "Mistake family")
    phone = add(admin, rao, kind="phone", value="9845012345")["contact"]
    keeper = create(admin, "Keeper family")
    add(admin, keeper, kind="phone", value="9845012345")

    removed = admin.post(f"/api/households/{rao['id']}/remove", json={"how": "phone"})

    assert removed.status_code == 200 and removed.json()["removed"] is True
    assert listed(admin, q="Mistake family") == [] and listed(admin, q="9845012345") == ["Keeper family"]
    assert read(admin, keeper)["contacts"][0]["shared_with"] == []  # a removed Household isn't reported
    entries = history(admin, rao)
    assert (entries[0]["action"], entries[0]["how"]) == ("household_removed", "phone")
    for method, path, body in (
        ("PATCH", "", {"name": "X"}),
        ("POST", "/guests", {"name": "X"}),
        ("POST", "/contacts", {"kind": "email", "value": "x@example.com"}),
        ("PATCH", f"/contacts/{phone['id']}", {"apps": []}),
        ("POST", f"/contacts/{phone['id']}/remove", {}),
    ):
        response = admin.request(method, f"/api/households/{rao['id']}{path}", json=body)
        assert (response.status_code, response.json()) == (404, {"error": "not_found"}), path
    again = admin.post(f"/api/households/{rao['id']}/remove")
    assert (again.status_code, again.json()) == (409, {"error": "already_removed"})
    assert len(history(admin, rao)) == len(entries)


# --- cross-Household access ---------------------------------------------------------------------


def test_another_households_contact_through_this_households_path_is_not_found_and_unchanged(admin):
    other_contact = read(admin, {"id": str(OTHER_HOUSEHOLD.id)})["contacts"][0]
    before_other = read(admin, {"id": str(OTHER_HOUSEHOLD.id)})
    before_known = read(admin, {"id": str(KNOWN_HOUSEHOLD.id)})
    base = f"/api/households/{KNOWN_HOUSEHOLD.id}/contacts/{other_contact['id']}"

    for response in (
        admin.patch(base, json={"value": "9845000000", "apps": ["signal"]}),
        admin.post(f"{base}/remove", json={}),
    ):
        assert (response.status_code, response.json()) == (404, {"error": "not_found"})
    assert read(admin, {"id": str(OTHER_HOUSEHOLD.id)}) == before_other
    assert read(admin, {"id": str(KNOWN_HOUSEHOLD.id)}) == before_known


def test_a_guest_of_another_household_cant_own_a_contact_here(admin):
    phone = read(admin, {"id": str(KNOWN_HOUSEHOLD.id)})["contacts"][0]
    stranger = str(OTHER_HOUSEHOLD.guests[0].id)

    response = admin.patch(f"/api/households/{KNOWN_HOUSEHOLD.id}/contacts/{phone['id']}", json={"owner_guest_id": stranger})

    assert (response.status_code, response.json()["fields"]) == (422, {"owner_guest_id": "invalid_owner"})


# --- the contact lookup (the module interface later specs call) --------------------------------


def test_the_contact_lookup_finds_every_live_household_with_a_phone_or_email_typed_any_way(admin, dev_db, clock):
    from conftest import _sa_url
    from wedding_api.db import create_engine
    from wedding_api.households import Households

    one, two = create(admin, "Lookup one"), create(admin, "Lookup two")
    add(admin, one, kind="phone", value="9845012345")
    add(admin, two, kind="phone", value="+91 98450 12345")
    add(admin, two, kind="email", value="Look@Example.com")
    engine = create_engine(_sa_url(dev_db))
    households = Households(engine, clock)

    assert households.lookup("phone", "098450-12345") == [{"id": one["id"], "name": "Lookup one"}, {"id": two["id"], "name": "Lookup two"}]
    assert households.lookup("email", " LOOK@example.COM") == [{"id": two["id"], "name": "Lookup two"}]
    assert households.lookup("phone", "not a number") == [] and households.lookup("postal", "x") == []
    admin.post(f"/api/households/{one['id']}/remove")
    assert households.lookup("phone", "9845012345") == [{"id": two["id"], "name": "Lookup two"}]
    engine.dispose()


# --- Contacts given when the Household is created (spec: POST /households takes optional Contacts) ----


def test_a_household_can_be_created_with_its_contacts_each_in_the_history(admin):
    other = create(admin, name="Other family")
    add(admin, other, kind="phone", value="98450 12345")
    made = admin.post(
        "/api/households",
        json={
            "name": "New family", "default_side": "groom", "preferred_channel": "email",
            "contacts": [
                {"kind": "phone", "value": "098450 12345", "apps": ["signal"]},
                {"kind": "email", "value": "New@Example.com"},
                {"kind": "postal", "address_lines": "1 Main Road", "city": "Mysuru", "postal_code": "570004"},
            ],
        },
    )
    assert made.status_code == 201, made.text
    contacts = read(admin, made.json())["contacts"]
    assert [(c["kind"], c["value"]) for c in contacts] == [("phone", "+919845012345"), ("email", "new@example.com"), ("postal", None)]
    assert [s["name"] for s in contacts[0]["shared_with"]] == ["Other family"]
    assert "unreachable_on_preferred_channel" not in made.json()["warnings"]
    assert sorted(e["action"] for e in history(admin, made.json())) == ["contact_added"] * 3 + ["household_created"]


def test_bad_or_repeated_contacts_on_create_are_refused_without_echo_and_nothing_is_made(admin):
    before = admin.get("/api/households", params={"limit": 200}).json()["total"]
    for contacts, fields in (
        ([{"kind": "phone", "value": "12345"}], {"contacts.0.value": "invalid_phone"}),
        ([{"kind": "fax", "value": "1"}], {"contacts.0.kind": "invalid_kind"}),
        ("nope", {"contacts": "invalid_contacts"}),
    ):
        response = admin.post("/api/households", json={"name": "X", "default_side": "bride", "contacts": contacts})
        assert response.status_code == 422 and response.json()["fields"] == fields, response.text
        assert "12345" not in response.text
    twice = admin.post(
        "/api/households",
        json={"name": "X", "default_side": "bride", "contacts": [{"kind": "email", "value": "a@b.co"}, {"kind": "email", "value": "A@B.co"}]},
    )
    assert twice.status_code == 409 and twice.json()["error"] == "already_linked"
    assert admin.get("/api/households", params={"limit": 200}).json()["total"] == before
