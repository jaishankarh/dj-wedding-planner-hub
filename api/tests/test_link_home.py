"""`GET /api/link/home` (Spec 4.3, #195): the Household home and the Guest home behind a Magic Link."""

import json

import pytest
from fastapi import Depends

from conftest import query
from staff_harness import Clock, accept_notice, clock, client, dev_db, make_client  # noqa: F401 (fixtures)
from test_ceremony_assets import signed_in, upload_ready
from wedding_api import logs, ops, route_policy
from wedding_api.app import create_app
from wedding_api.magic_links import answer_scope, gated_scope, link_scope
from wedding_api.route_policy import MAGIC_LINK, NOT_ANSWERS, answer_routes, undeclared_routes
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import build_cast

CAST = build_cast()
FIRST = CAST.households[0]  # the Known Seed Guest's; invited to the Muhurtham and the Reception
SECOND = CAST.households[1]  # invited to the Reception; its first Guest alone to the Muhurtham
SEVENTH = CAST.households[6]  # invited to both; its last Guest Excluded from the Muhurtham
MUHURTHAM, RECEPTION, HALDI = (str(ceremony_id(k)) for k in ("muhurtham", "reception", "haldi"))
NOT_FOUND = {"error": "link_not_found"}


@pytest.fixture
def links(client):
    return client.app.state.links


def home(client, token, query_string=""):
    return client.get(f"/api/link/home{query_string}", headers={"X-Link-Token": token})


def by_id(items):
    return {item["id"]: item for item in items}


def test_a_household_link_shows_its_household_guests_and_the_ceremonies_each_is_invited_to(client, links):
    response = home(client, links.issue(household=SEVENTH.id), "?lang=en")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert body["kind"] == "household" and body["opens_on"] is None
    assert body["household"]["name"]
    guests = by_id(body["guests"])
    assert set(guests) == {str(g.id) for g in SEVENTH.guests}
    assert {g["name"] for g in guests.values()} == {g.name for g in SEVENTH.guests}
    assert {g["age_group"] for g in guests.values()} <= {"adult", "teen", "child", "infant"}
    assert guests[str(SEVENTH.guests[0].id)]["ceremonies"] == [MUHURTHAM, RECEPTION]
    assert [c["id"] for c in body["ceremonies"]] == [MUHURTHAM, RECEPTION]  # the programme's order


def test_an_excluded_guest_has_no_row_for_that_ceremony(client, links):
    guests = by_id(home(client, links.issue(household=SEVENTH.id)).json()["guests"])

    assert guests[str(SEVENTH.guests[-1].id)]["ceremonies"] == [RECEPTION]


def test_a_ceremony_shows_its_kind_city_day_and_venue(client, links):
    body = home(client, links.issue(household=FIRST.id), "?lang=en").json()

    muhurtham = by_id(body["ceremonies"])[MUHURTHAM]
    del muhurtham["assets"], muhurtham["external_links"]  # their own tests below
    assert muhurtham == {
        "id": MUHURTHAM, "name": "Muhurtham", "kind": "marriage", "city": "Bengaluru",
        "date": "Sunday, 14 February 2027", "start_time": "7:30\u202fAM", "date_tba": False,
        "venue": "Seed Palace Grounds", "venue_tba": False,
    }


def test_a_ceremony_with_no_date_or_venue_says_so(client, links, dev_db):
    query(dev_db, f"UPDATE household_invitations SET ceremony_id = '{HALDI}' WHERE household_id = '{FIRST.id}' AND ceremony_id = '{RECEPTION}'")

    haldi = by_id(home(client, links.issue(household=FIRST.id), "?lang=en").json()["ceremonies"])[HALDI]

    assert (haldi["date"], haldi["date_tba"], haldi["start_time"]) == ("Date to be announced", True, None)
    assert (haldi["venue"], haldi["venue_tba"]) == ("Venue to be announced", True)


def test_a_guest_link_opens_on_its_own_guest_and_lists_the_rest_of_its_household(client, links):
    own = SEVENTH.guests[2]

    token = links.issue(household=SEVENTH.id, guest=own.id)
    accept_notice(client, token)  # each Guest Link accepts for itself (only the first Guest is seeded as having)

    body = home(client, token).json()

    assert body["kind"] == "guest" and body["opens_on"] == str(own.id)
    assert body["guests"][0]["id"] == str(own.id)
    assert {g["id"] for g in body["guests"]} == {str(g.id) for g in SEVENTH.guests}


def test_an_individual_invitation_shows_for_that_guest_only(client, links):
    guests = by_id(home(client, links.issue(household=SECOND.id)).json()["guests"])

    first, *others = SECOND.guests
    assert MUHURTHAM in guests[str(first.id)]["ceremonies"]
    assert all(MUHURTHAM not in guests[str(g.id)]["ceremonies"] for g in others)


def test_the_page_reads_in_the_asked_language_else_the_households_preferred_one(client, links, dev_db):
    assert ops.main(["translate-catalogue"]) == 0
    query(dev_db, f"UPDATE households SET preferred_language = 'ta' WHERE id = '{FIRST.id}'")
    token = links.issue(household=FIRST.id)

    def name(query_string=""):
        body = home(client, token, query_string).json()
        return body["language"], by_id(body["ceremonies"])[MUHURTHAM]["name"]

    assert name() == ("ta", "[த] Muhurtham")
    assert name("?lang=kn") == ("kn", "[ಕ] Muhurtham")
    assert name("?lang=en") == ("en", "Muhurtham")
    assert name("?lang=xx") == ("ta", "[த] Muhurtham")  # one we don't have


@pytest.mark.parametrize("gone", ["household", "guest", "proposed"])
def test_a_link_whose_household_or_guest_is_gone_answers_like_an_unknown_link(client, links, dev_db, gone):
    guest = FIRST.guests[0]
    token = links.issue(household=FIRST.id, guest=guest.id)
    changes = {
        "household": f"UPDATE households SET removed_at = now() WHERE id = '{FIRST.id}'",
        "guest": f"UPDATE guests SET removed_at = now() WHERE id = '{guest.id}'",
        "proposed": f"UPDATE households SET planning_status = 'proposed', accepted_at = NULL, accepted_by = NULL WHERE id = '{FIRST.id}'",
    }
    query(dev_db, changes[gone])

    response = home(client, token)

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert response.headers["Cache-Control"] == "no-store"


def test_nothing_about_cost_contacts_or_staff_notes_is_sent(client, links):
    body = home(client, links.issue(household=FIRST.id)).json()

    assert set(body) == {"kind", "language", "opens_on", "household", "guests", "ceremonies"}
    assert set(body["household"]) == {"name"}
    assert all(set(g) == {"id", "name", "age_group", "ceremonies"} for g in body["guests"])


def test_no_name_or_token_in_a_log_line(client, links):
    token = links.issue(household=FIRST.id)
    with logs.capture() as lines:
        home(client, token)

    text = json.dumps(lines, ensure_ascii=False)
    assert lines and token not in text
    assert not any(g.name in text for g in FIRST.guests)


# --- Ceremony Assets and External Links (#206) ----------------------------------------------


@pytest.fixture
def admin(make_client):
    return signed_in(make_client, "admin-1")


def ceremonies_of(client, links, household=FIRST, query_string="?lang=en"):
    return by_id(home(client, links.issue(household=household.id), query_string).json()["ceremonies"])


def test_a_ceremony_shows_its_assets_with_their_public_address_and_its_external_links(client, links):
    shown = ceremonies_of(client, links)

    clip, card = sorted(shown[MUHURTHAM]["assets"], key=lambda a: a["kind"] != "video")
    assert set(card) == set(clip) == {"id", "kind", "language", "url", "content_type"}
    assert (card["kind"], card["language"], card["content_type"]) == ("card", None, "image/png")
    assert (clip["kind"], clip["language"], clip["content_type"]) == ("video", None, "video/mp4")
    served = client.get(card["url"])
    assert served.status_code == 200 and served.headers["content-type"] == "image/png"
    assert set(shown[MUHURTHAM]["external_links"]) == {"photo_album", "live_stream"}
    assert all(url.startswith("https://") for url in shown[MUHURTHAM]["external_links"].values())
    assert shown[RECEPTION]["external_links"] == {}


def test_nothing_of_a_ceremony_the_household_is_not_invited_to_is_sent(client, links, admin):
    haldi = upload_ready(admin, HALDI, label="Haldi only card")
    assert admin.put(f"/api/ceremonies/{HALDI}/external-links/photo_album", json={"url": "https://haldi.seed-wedding.invalid/a"}).status_code == 200

    text = home(client, links.issue(household=FIRST.id)).text

    for secret in (haldi["id"], haldi["address"], "Haldi only card", "haldi.seed-wedding.invalid"):
        assert secret not in text


def test_the_pages_language_picks_the_shared_asset_first_and_retired_ones_are_gone(client, links, admin):
    base = f"/api/ceremonies/{RECEPTION}/assets"
    kannada = upload_ready(admin, RECEPTION, label="Kannada card", language="kn")
    retired = upload_ready(admin, RECEPTION, label="Old card")
    assert admin.post(f"{base}/{kannada['id']}/shared-by-default").status_code == 200
    assert admin.post(f"{base}/{retired['id']}/retire").status_code == 200

    token = links.issue(household=FIRST.id)

    def shown(language):
        answer = home(client, token, f"?lang={language}")
        assert "Kannada card" not in answer.text  # a label is staff wording, for staff only
        return [a["language"] for a in by_id(answer.json()["ceremonies"])[RECEPTION]["assets"]]

    assert shown("kn") == ["kn", None]
    assert shown("en") == [None, "kn"]


# --- Answer routes: the flag Spec 4.1's Privacy Notice gate reads -----------------------------


def test_the_inventory_reports_answer_routes(dev_db, monkeypatch):
    app = create_app()

    @app.put("/api/link-test-only/answer")
    def answer(scope=Depends(answer_scope)):
        return {}

    monkeypatch.setattr(route_policy, "MAGIC_LINK", MAGIC_LINK | {("PUT", "/api/link-test-only/answer")})

    assert ("PUT", "/api/link-test-only/answer") in answer_routes(app)
    assert undeclared_routes(app) == []


def test_a_link_write_route_that_isnt_an_answer_route_fails_the_inventory(dev_db, monkeypatch):
    app = create_app()

    @app.put("/api/link-test-only/forgot")
    def forgot(scope=Depends(gated_scope)):
        return {}

    monkeypatch.setattr(route_policy, "MAGIC_LINK", MAGIC_LINK | {("PUT", "/api/link-test-only/forgot")})
    assert undeclared_routes(app) == ["PUT /api/link-test-only/forgot: a Magic Link write route must take answer_scope"]

    monkeypatch.setattr(route_policy, "NOT_ANSWERS", NOT_ANSWERS | {("PUT", "/api/link-test-only/forgot")})
    assert undeclared_routes(app) == []


def test_reading_the_home_is_not_an_answer(client):
    assert ("GET", "/api/link/home") not in answer_routes(client.app)
