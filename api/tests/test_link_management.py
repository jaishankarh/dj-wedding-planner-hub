"""Staff link management (Spec 4.3, #205): see, issue, reissue and revoke a Household's Household
Link and Guest Links. Through the HTTP API against a real PostgreSQL with the seed wedding; a link
is shown only in the answer that issues it, and works or not through `GET /api/link`."""

import threading
import time
import uuid

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.link_management import LinkManagement
from wedding_api.seed_data import staff_id

NEW = {"name": "Rao family", "default_side": "bride", "guests": [{"name": "Padma Rao"}, {"name": "Suresh Rao"}]}


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


@pytest.fixture
def boss(make_client):
    person = make_client()
    sign_in_as(person, "super-admin")
    return person


def create(person, body=NEW):
    response = person.post("/api/households", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def links(person, household):
    response = person.get(f"/api/households/{household['id']}/links")
    assert response.status_code == 200, response.text
    return response.json()


def post(person, household, action="", guest=None):
    body = {} if guest is None else {"guest_id": guest["id"]}
    path = f"/api/households/{household['id']}/links"
    return person.post(f"{path}/{action}" if action else path, json=body)


def kind_of(person, address):
    """What the link opens, as a Guest's phone would: its kind, or None for "this link doesn't work"."""
    response = person.get("/api/link", headers={"X-Link-Token": address.split("#")[1]})
    return response.json()["kind"] if response.status_code == 200 else None


def actions(person, household):
    entries = person.get(f"/api/households/{household['id']}/history").json()["entries"]
    return [(e["action"], e["guest_id"]) for e in entries if e["action"].startswith("link_")]


def test_a_new_household_has_no_links(admin):
    household = create(admin)

    assert links(admin, household) == {
        "household": {"live": False, "issued_at": None, "issued_by": None},
        "guests": [
            {"guest_id": g["id"], "name": g["name"], "minor": False, "live": False, "issued_at": None, "issued_by": None}
            for g in household["guests"]
        ],
    }


def test_the_household_link_is_issued_once_shown_once_and_says_who_issued_it(admin, clock):
    household = create(admin)

    issued = post(admin, household)

    assert issued.status_code == 201, issued.text
    assert issued.headers["Cache-Control"] == "no-store"
    address = issued.json()["link"]
    assert address.startswith("http://127.0.0.1:5173/h#")
    assert kind_of(admin, address) == "household"
    shown = links(admin, household)["household"]
    assert shown == {
        "live": True, "issued_at": shown["issued_at"],
        "issued_by": {"id": str(staff_id("admin-1")), "name": "Arvind Seedwell"},
    }
    assert shown["issued_at"].startswith("2027-01-04")
    assert address.split("#")[1] not in admin.get(f"/api/households/{household['id']}/links").text
    again = post(admin, household)
    assert (again.status_code, again.json()) == (409, {"error": "link_exists"})
    assert kind_of(admin, address) == "household"
    assert actions(admin, household) == [("link_issued", None)]


def test_an_adult_guest_has_their_own_link(admin):
    household = create(admin)
    padma = household["guests"][0]

    address = post(admin, household, guest=padma).json()["link"]

    assert "/g#" in address and kind_of(admin, address) == "guest"
    listed = links(admin, household)
    assert [g["live"] for g in listed["guests"]] == [True, False]
    assert listed["household"]["live"] is False
    assert actions(admin, household) == [("link_issued", padma["id"])]


def test_reissuing_stops_the_old_link_at_once(admin):
    household = create(admin)
    old = post(admin, household).json()["link"]

    answer = post(admin, household, "reissue")

    assert answer.status_code == 200, answer.text
    fresh = answer.json()["link"]
    assert fresh != old
    assert (kind_of(admin, old), kind_of(admin, fresh)) == (None, "household")
    assert actions(admin, household) == [("link_reissued", None), ("link_issued", None)]


def test_revoking_stops_the_link_and_only_that_one(admin):
    household = create(admin)
    padma = household["guests"][0]
    whole = post(admin, household).json()["link"]
    own = post(admin, household, guest=padma).json()["link"]

    answer = post(admin, household, "revoke", guest=padma)

    assert answer.status_code == 200, answer.text
    assert (kind_of(admin, whole), kind_of(admin, own)) == ("household", None)
    assert actions(admin, household)[0] == ("link_revoked", padma["id"])
    again = post(admin, household, "revoke", guest=padma)
    assert (again.status_code, again.json()) == (409, {"error": "no_live_link"})
    assert links(admin, household)["guests"][0]["live"] is False


def test_each_change_logs_ids_only_and_never_the_token(admin):
    household = create(admin)
    padma = household["guests"][0]
    with logs.capture() as lines:
        first = post(admin, household, guest=padma).json()["link"]
        second = post(admin, household, "reissue", guest=padma).json()["link"]
        post(admin, household, "revoke", guest=padma)

    written = [line for line in lines if str(line.get("event", "")).startswith("link ")]
    assert [(w["event"], w["household"], w["guest"], w["by"], w["kind"]) for w in written] == [
        (f"link {what}", household["id"], padma["id"], str(staff_id("admin-1")), "guest")
        for what in ("issued", "reissued", "revoked")
    ]
    text = str(lines)
    for secret in (first.split("#")[1], second.split("#")[1], "Padma"):
        assert secret not in text


# --- Refusals --------------------------------------------------------------------------------


def minor(person, household, name="Suresh Rao"):
    """Make a Guest a minor through the Household screen's own route."""
    guest = next(g for g in household["guests"] if g["name"] == name)
    response = person.patch(f"/api/households/{household['id']}/guests/{guest['id']}", json={"stated_age": 9})
    assert response.status_code == 200, response.text
    return guest


def test_a_minor_never_gets_a_guest_link(boss):
    household = create(boss)
    suresh = minor(boss, household)

    for action in ("", "reissue", "revoke"):
        answer = post(boss, household, action, guest=suresh)
        assert (answer.status_code, answer.json()) == (409, {"error": "minor_no_guest_link"}), action
    listed = links(boss, household)["guests"]
    assert [(g["name"], g["minor"], g["live"]) for g in listed] == [("Padma Rao", False, False), ("Suresh Rao", True, False)]
    assert post(boss, household).status_code == 201  # the Household Link is how they are reached


def test_a_guest_who_turns_minor_has_their_link_revoked(boss):
    household = create(boss)
    suresh = next(g for g in household["guests"] if g["name"] == "Suresh Rao")
    padma = household["guests"][0]
    whole = post(boss, household).json()["link"]
    theirs = post(boss, household, guest=suresh).json()["link"]
    hers = post(boss, household, guest=padma).json()["link"]

    minor(boss, household)

    assert (kind_of(boss, theirs), kind_of(boss, hers), kind_of(boss, whole)) == (None, "guest", "household")
    assert actions(boss, household)[0] == ("link_revoked", suresh["id"])


def test_a_birth_date_that_makes_a_guest_a_minor_revokes_too_and_an_adult_age_does_not(boss):
    household = create(boss)
    padma = household["guests"][0]
    address = post(boss, household, guest=padma).json()["link"]
    path = f"/api/households/{household['id']}/guests/{padma['id']}"

    assert boss.patch(path, json={"stated_age": 40}).status_code == 200
    assert kind_of(boss, address) == "guest"
    assert boss.patch(path, json={"birth_date": "2020-05-01"}).status_code == 200
    assert kind_of(boss, address) is None


def test_removing_a_guest_or_the_household_revokes_their_links(admin):
    household = create(admin)
    padma, suresh = household["guests"]
    whole = post(admin, household).json()["link"]
    hers = post(admin, household, guest=padma).json()["link"]
    his = post(admin, household, guest=suresh).json()["link"]

    assert admin.post(f"/api/households/{household['id']}/guests/{padma['id']}/remove", json={}).status_code == 200
    assert (kind_of(admin, hers), kind_of(admin, his), kind_of(admin, whole)) == (None, "guest", "household")
    assert post(admin, household, "reissue", guest=padma).status_code == 404
    assert admin.post(f"/api/households/{household['id']}/remove", json={}).status_code == 200

    assert (kind_of(admin, his), kind_of(admin, whole)) == (None, None)
    assert admin.get(f"/api/households/{household['id']}/links").status_code == 404
    assert post(admin, household).status_code == 404
    assert sorted(actions(admin, household), key=str).count(("link_revoked", None)) == 1


def test_a_guest_of_another_household_and_an_unknown_household_are_not_found(admin):
    household = create(admin)
    other = create(admin, {**NEW, "name": "Iyer family"})

    for guest in (other["guests"][0], {"id": "6f0c0b9e-0000-4000-8000-000000000000"}):
        answer = post(admin, household, guest=guest)
        assert (answer.status_code, answer.json()) == (404, {"error": "not_found"})
    assert post(admin, {"id": "6f0c0b9e-0000-4000-8000-000000000000"}).status_code == 404
    assert post(admin, {"id": "nonsense"}).status_code == 404
    assert links(admin, other)["guests"][0]["live"] is False


@pytest.mark.parametrize("body", ['[1]', '"x"', '{"guest_id": "secret-thing"}', '{"guest_id": 4}', '{"guest": "secret-thing"}', 'secret-thing'])
def test_a_malformed_body_is_422_without_echo_and_changes_nothing(admin, body):
    household = create(admin)

    for path in ("links", "links/reissue", "links/revoke"):
        answer = admin.post(f"/api/households/{household['id']}/{path}", content=body, headers={"Content-Type": "application/json"})

        assert answer.status_code == 422, path
        assert answer.json()["error"] == "invalid_request"
        assert "secret" not in answer.text
    assert links(admin, household)["household"]["live"] is False


def test_a_link_issued_at_the_same_moment_is_link_exists_not_a_failure(admin):
    household = create(admin)
    store = admin.app.state.links
    engine = store._engine
    answers = []

    with engine.connect() as conn:
        other = conn.begin()
        store.issue_on(conn, uuid.UUID(household["id"]), None, None)  # not yet committed: unseen by the request
        request = threading.Thread(target=lambda: answers.append(post(admin, household)))
        request.start()
        time.sleep(0.5)
        other.commit()
        request.join(10)

    assert (answers[0].status_code, answers[0].json()) == (409, {"error": "link_exists"})


@pytest.mark.parametrize("who", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_are_refused(make_client, admin, who):
    household = create(admin)
    person = make_client()
    sign_in_as(person, who)

    answers = [person.get(f"/api/households/{household['id']}/links")] + [post(person, household, a) for a in ("", "reissue", "revoke")]

    assert {(r.status_code, r.json()["error"]) for r in answers} == {(403, "forbidden")}
    assert links(admin, household)["household"]["live"] is False


# --- The sendable link (Specs 4.4, 4.5) -------------------------------------------------------


def test_the_sendable_link_issues_when_none_is_live_and_otherwise_replaces_and_says_so(admin, clock):
    household = create(admin)
    managing = LinkManagement(admin.app.state.links._engine, admin.app.state.links, clock, "https://app.example.org")
    hid, actor = uuid.UUID(household["id"]), staff_id("admin-1")

    first = managing.sendable_link(hid, actor_id=actor)
    second = managing.sendable_link(hid, actor_id=actor)

    assert (first.replaced, second.replaced) == (False, True)
    assert first.address.startswith("https://app.example.org/h#")
    assert (kind_of(admin, first.address), kind_of(admin, second.address)) == (None, "household")
    assert actions(admin, household) == [("link_reissued", None), ("link_issued", None)]
