"""Sending an Invitation personally, over the HTTP API (Spec 4.4, #214): compose, record on tap,
"I didn't send it", history, Invitation status on My Circle and the Households list. Against a real
PostgreSQL with the seed wedding."""

import json
import re
import uuid
from dataclasses import replace
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from conftest import query, roles_env
from wedding_api import logs, ops
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_contacts, household_proposers, staff_id

CAST = build_cast()
PROPOSERS = household_proposers(CAST)
KNOWN = CAST.households[0]  # accepted under inviter-1
CONTACTS = household_contacts(CAST)
MINE = next(  # accepted under inviter-2, with an email Contact, never sent in the seed
    h for h in CAST.households[10:] if PROPOSERS[h.key] == "inviter-2" and any(c.kind == "email" for c in CONTACTS[h.key])
)
NOT_FOUND = {"error": "not_found"}
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
PLACEHOLDER = "{household_link}"


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


@pytest.fixture
def sender(who):
    assert PROPOSERS[MINE.key] == "inviter-2"
    return who("inviter-2")


def base(household):
    return f"/api/households/{household.id}"


def preview(person, household=MINE, **params):
    return person.get(f"{base(household)}/invitation/compose", params=params)


def compose(person, household=MINE, **body):
    return person.post(f"{base(household)}/invitation/compose", json=body)


def tap(person, composed, household=MINE, **changes):
    body = {
        "client_id": str(uuid.uuid4()), "channel": "email", "contact_id": composed["contacts"][0]["id"],
        "language": composed["language"], "message_version": composed["message_version"],
        "ceremony_ids": [c["id"] for c in composed["ceremonies"]], **changes,
    }
    return person.post(f"{base(household)}/dispatches", json=body)


def history(person, household=MINE):
    response = person.get(f"{base(household)}/dispatches")
    assert response.status_code == 200, response.text
    return response.json()


def opens(person, address):
    response = person.get("/api/link", headers={"X-Link-Token": address.split("#")[1]})
    return response.json() if response.status_code == 200 else None


# --- the message ------------------------------------------------------------------------------


def test_the_message_names_the_households_own_ceremonies_link_and_sender_and_no_guest(sender):
    response = compose(sender)

    assert response.status_code == 200, response.text
    message = response.json()
    invited = [c["name"] for c in message["ceremonies"]]
    assert message["language"] == MINE.guests[0].preferred_language == message["preferred_language"]
    assert message["subject"]
    link = message["household_link"]
    assert link and link in message["text"] and PLACEHOLDER not in message["text"]
    assert "Reception" in " ".join(invited)
    for guest in MINE.guests:
        assert guest.name not in message["text"] and guest.phone not in message["text"]
    assert message["text"].rstrip().endswith(sender.get("/api/auth/me").json()["name"])


def test_the_link_opens_that_household_and_no_other(sender, client):
    link = compose(sender).json()["household_link"]

    opened = client.get("/api/link/home", headers={"X-Link-Token": link.split("#")[1]}).json()

    text = json.dumps(opened)
    assert MINE.guests[0].name in text and KNOWN.guests[0].name not in text


def test_the_preview_issues_no_link(sender):
    response = preview(sender)

    assert response.status_code == 200, response.text
    body = response.json()
    assert PLACEHOLDER in body["text"] and body["household_link"] is None
    assert body["link_live"] is False
    assert preview(sender).json()["link_live"] is False


def test_composing_again_replaces_the_link_and_says_so(sender, client):
    first = compose(sender).json()
    assert (first["link_replaced"], preview(sender).json()["link_live"]) == (False, True)

    second = compose(sender).json()

    assert second["link_replaced"] is True
    assert opens(client, first["household_link"]) is None
    assert opens(client, second["household_link"]) is not None


def test_each_language_says_date_to_be_announced_and_can_be_switched_per_send(sender, who):
    invited = who("admin-1").post(f"{base(MINE)}/invitations", json={"ceremony_id": str(ceremony_id("haldi"))})  # undated
    assert invited.status_code == 201, invited.text
    assert ops.main(["translate-catalogue"]) == 0

    seen = {}
    for language in ("en", "kn", "ta", "hi"):
        message = preview(sender, language=language).json()
        assert message["language"] == language
        seen[language] = message["text"]
    announced = {l: sender.get(f"/api/translations/{l}").json().get("ceremony.date_tba") for l in seen}
    for language, text in seen.items():
        assert announced[language] in text
    assert len(set(seen.values())) == 4


def test_only_the_resolvers_ceremonies_are_listed(sender, who):
    before = [c["id"] for c in preview(sender).json()["ceremonies"]]
    assert str(ceremony_id("haldi")) not in before

    who("admin-1").post(f"{base(MINE)}/invitations", json={"ceremony_id": str(ceremony_id("haldi"))})

    assert str(ceremony_id("haldi")) in [c["id"] for c in preview(sender).json()["ceremonies"]]


def test_a_household_invited_to_nothing_is_refused(sender, who):
    admin = who("admin-1")
    for ceremony in preview(sender).json()["ceremonies"]:
        assert admin.post(f"{base(MINE)}/invitations/{ceremony['id']}/end", json={}).status_code == 200

    for response in (preview(sender), compose(sender)):
        assert (response.status_code, response.json()) == (409, {"error": "no_invitations"})


def test_a_household_with_no_email_or_app_number_cannot_be_messaged(sender, who):
    admin = who("admin-1")
    household = admin.get(base(MINE)).json()
    for contact in household["contacts"]:
        if contact["kind"] in ("email", "phone"):
            assert admin.post(f"{base(MINE)}/contacts/{contact['id']}/remove", json={}).status_code == 200

    for response in (preview(sender), compose(sender)):
        assert (response.status_code, response.json()) == (409, {"error": "not_reachable"})


def test_outside_production_an_address_is_given_only_if_the_allow_list_allows_it(app_env, make_client):
    refused = make_client()
    sign_in_as(refused, "inviter-2")
    message = preview(refused).json()
    assert message["test_mode"] is True
    assert message["contacts"][0]["value"] and message["contacts"][0]["mailto_address"] is None

    app_env(email_allow_list=message["contacts"][0]["value"])
    allowed = make_client()
    sign_in_as(allowed, "inviter-2")
    assert preview(allowed).json()["contacts"][0]["mailto_address"] == message["contacts"][0]["value"]


# --- recording --------------------------------------------------------------------------------


def test_one_tap_records_one_personal_email_dispatch_even_when_retried(sender):
    composed = compose(sender).json()
    client_id = str(uuid.uuid4())

    first = tap(sender, composed, client_id=client_id)
    again = tap(sender, composed, client_id=client_id)

    assert (first.status_code, again.status_code) == (201, 200), (first.text, again.text)
    assert first.json()["id"] == again.json()["id"]
    assert first.json()["invitation_status"] == {"status": "sent", "mode": "personal"}
    [dispatch] = history(sender)["dispatches"]
    assert (dispatch["channel"], dispatch["mode"], dispatch["status"], dispatch["contact_kind"]) == ("email", "personal", "opened", "email")
    assert [c["id"] for c in dispatch["ceremonies"]] == [c["id"] for c in composed["ceremonies"]]
    assert dispatch["can_mark_not_sent"] is True


def test_the_log_stores_no_message_link_or_contact_value(sender, dev_db):
    composed = compose(sender).json()
    tap(sender, composed)
    stored = json.dumps([[str(v) for v in row] for table in (
        "invitation_dispatches", "dispatch_ceremonies", "dispatch_assets", "dispatch_status_events"
    ) for row in query(dev_db, f"SELECT * FROM {table}")])

    assert composed["contacts"][0]["value"] not in stored
    assert composed["household_link"].split("#")[1] not in stored
    assert composed["subject"] not in stored


def test_i_didnt_send_it_turns_the_status_back_and_keeps_both_events(sender):
    made = tap(sender, compose(sender).json()).json()

    response = sender.post(f"/api/dispatches/{made['id']}/not-sent")

    assert response.status_code == 200, response.text
    assert response.json()["invitation_status"] == {"status": "not_sent", "mode": None}
    [dispatch] = history(sender)["dispatches"]
    assert (dispatch["status"], [e["status"] for e in dispatch["events"]]) == ("not_sent", ["opened", "not_sent"])
    assert dispatch["can_mark_not_sent"] is False
    assert preview(sender).json()["last_dispatch"] is None


def test_only_the_sender_or_a_manage_invitations_holder_marks_it_not_sent(sender, who):
    made = tap(sender, compose(sender).json()).json()
    other = who("inviter-3")  # has Own Household and added entries, not MINE
    assert other.post(f"/api/dispatches/{made['id']}/not-sent").status_code == 404

    admin = who("admin-2")
    assert admin.post(f"/api/dispatches/{made['id']}/not-sent").status_code == 200


def test_a_holder_of_send_to_circle_in_reach_who_did_not_send_it_is_refused(sender, who):
    boss = who("super-admin")
    made = tap(boss, compose(boss).json()).json()

    response = sender.post(f"/api/dispatches/{made['id']}/not-sent")

    assert (response.status_code, response.json()) == (403, FORBIDDEN)


def test_sending_again_warns_with_the_last_dispatch_and_is_allowed(sender, clock):
    tap(sender, compose(sender).json())
    clock.advance(hours=1)

    warned = preview(sender).json()["last_dispatch"]

    assert (warned["channel"], warned["mode"], warned["sender"]["name"]) == ("email", "personal", sender.get("/api/auth/me").json()["name"])
    assert warned["at"].startswith("2027-01-04T09:00")
    assert tap(sender, compose(sender).json()).status_code == 201
    assert len(history(sender)["dispatches"]) == 2


@pytest.mark.parametrize(
    "changes, fields",
    [
        ({"client_id": "nope"}, {"client_id": "invalid_client_id"}),
        ({"channel": "hand_delivery"}, {"channel": "invalid_channel"}),
        ({"channel": "whatsapp"}, {"contact_id": "invalid_contact"}),
        ({"contact_id": "6f0c0b9e-0000-4000-8000-000000000000"}, {"contact_id": "invalid_contact"}),
        ({"language": "fr"}, {"language": "invalid_language"}),
        ({"message_version": "<script>"}, {"message_version": "invalid_message_version"}),
        ({"ceremony_ids": ["6f0c0b9e-0000-4000-8000-000000000000"]}, {"ceremony_ids": "invalid_ceremonies"}),
        ({"ceremony_ids": []}, {"ceremony_ids": "invalid_ceremonies"}),
        ({"mode": "bulk"}, {"body": "unknown_field"}),
    ],
)
def test_a_dispatch_that_does_not_fit_is_refused_by_field(sender, changes, fields):
    response = tap(sender, preview(sender).json(), **changes)

    assert (response.status_code, response.json()) == (422, {"error": "invalid_request", "fields": fields})
    assert history(sender)["dispatches"] == []


def test_a_ceremony_the_household_is_not_invited_to_cannot_be_recorded(sender):
    composed = preview(sender).json()
    listed = [c["id"] for c in composed["ceremonies"]]

    response = tap(sender, composed, ceremony_ids=[*listed, str(ceremony_id("haldi"))])

    assert (response.status_code, response.json()) == (422, {"error": "invalid_request", "fields": {"ceremony_ids": "invalid_ceremonies"}})
    assert history(sender)["dispatches"] == []


def test_a_retried_tap_is_answered_after_the_invitation_has_ended(sender, who):
    composed = compose(sender).json()
    client_id = str(uuid.uuid4())
    first = tap(sender, composed, client_id=client_id).json()
    for ceremony in composed["ceremonies"]:
        assert who("admin-1").post(f"{base(MINE)}/invitations/{ceremony['id']}/end", json={}).status_code == 200

    again = tap(sender, composed, client_id=client_id)
    new = tap(sender, composed)

    assert (again.status_code, again.json()["id"]) == (200, first["id"])
    assert (new.status_code, new.json()) == (409, {"error": "no_invitations"})


def test_a_proposed_household_is_not_found_for_everyone(who, dev_db):
    query(dev_db, f"UPDATE households SET planning_status = 'proposed' WHERE id = '{MINE.id}'")

    for key in ("super-admin", "admin-1", "inviter-2"):
        person = who(key)
        for response in (preview(person), compose(person), person.get(f"{base(MINE)}/dispatches")):
            assert (response.status_code, response.json()) == (404, NOT_FOUND)


# --- status where staff see the Household ------------------------------------------------------


def test_the_circle_list_shows_invitation_status_and_filters_not_sent(sender):
    listed = sender.get("/api/circle").json()["households"]
    by_id = {h["id"]: h["invitation_status"] for h in listed}
    assert by_id[str(MINE.id)] == {"status": "not_sent", "mode": None}

    tap(sender, compose(sender).json())

    by_id = {h["id"]: h["invitation_status"] for h in sender.get("/api/circle").json()["households"]}
    assert by_id[str(MINE.id)] == {"status": "sent", "mode": "personal"}
    left = {h["id"] for h in sender.get("/api/circle?invitation_status=not_sent").json()["households"]}
    assert str(MINE.id) not in left
    assert left == {i for i, s in by_id.items() if s["status"] == "not_sent"}
    assert all(sender.get(f"/api/circle/{i}").status_code == 200 for i in left)


def test_the_households_list_shows_invitation_status_and_filters_it(who, sender):
    admin = who("admin-1")
    tap(sender, compose(sender).json())

    sent = admin.get("/api/households?invitation_status=sent&limit=200").json()
    not_sent = admin.get("/api/households?invitation_status=not_sent&limit=200").json()
    everyone = admin.get("/api/households?limit=200").json()

    assert str(MINE.id) in {h["id"] for h in sent["households"]}
    assert str(MINE.id) not in {h["id"] for h in not_sent["households"]}
    others = sum(admin.get(f"/api/households?invitation_status={s}&limit=200").json()["total"] for s in ("queued", "delivered", "bounced"))
    assert sent["total"] + not_sent["total"] + others == everyone["total"]
    assert {h["id"]: h["invitation_status"]["status"] for h in everyone["households"]}[str(MINE.id)] == "sent"


def test_an_unknown_status_filter_is_refused(who):
    for key, path in (("admin-1", "/api/households"), ("inviter-1", "/api/circle")):
        response = who(key).get(f"{path}?invitation_status=opened")
        assert response.json() == {"error": "invalid_request", "fields": {"invitation_status": "invalid_invitation_status"}}


def test_send_to_circle_is_an_admin_default(who):
    held = who("admin-1").get("/api/my-access").json()["permissions"]

    assert "send_to_circle" in held


def test_a_schedule_change_reaches_the_households_already_sent(sender, who):
    from wedding_api import schedule_changes
    from wedding_api.db import create_engine

    engine = create_engine(sender.app.state.settings.database_url)

    def reached():
        with engine.connect() as conn:
            return schedule_changes.reach_provider(conn, ceremony_id("reception"))["households"]

    before = reached()
    tap(sender, compose(sender).json())

    assert reached() == before + 1
    engine.dispose()


# --- logs ---------------------------------------------------------------------------------------


def test_a_send_and_a_not_sent_leave_no_contact_message_or_token_in_a_log_line(who):
    lines = []
    with logs.watch(lambda line: lines.append(json.dumps(line))):
        boss = who("super-admin")
        composed = compose(boss, KNOWN).json()
        made = tap(boss, composed, KNOWN)
        assert made.status_code == 201, made.text
        boss.post(f"/api/dispatches/{made.json()['id']}/not-sent")
    written = "\n".join(lines)
    token = composed["household_link"].split("#")[1]
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["phone"], token, composed["subject"]):
        assert secret not in written
    assert "invitation dispatched" in written and str(KNOWN.id) in written


# --- seed ----------------------------------------------------------------------------------------


def test_the_seed_has_every_personal_status_and_households_never_sent(dev_db):
    statuses = {r[0] for r in query(dev_db, "SELECT status FROM invitation_dispatches WHERE mode = 'personal'")}
    assert statuses == {"opened", "not_sent"}
    bulk = {r[0] for r in query(dev_db, "SELECT status FROM invitation_dispatches WHERE mode = 'bulk'")}
    assert bulk == {"handed_over", "delivered", "bounced", "failed", "cancelled"}
    never = query(dev_db, "SELECT count(*) FROM households h WHERE planning_status = 'accepted' AND NOT EXISTS (SELECT 1 FROM invitation_dispatches d WHERE d.household_id = h.id)")
    assert never[0][0] > 0


# --- WhatsApp, Signal and Telegram in Personal mode (#215) --------------------------------------


def family(person, *contacts, preferred=None):
    """A new accepted Household invited to the Reception, with these Contacts."""
    body = {
        "name": f"Chooser family {uuid.uuid4().hex[:6]}", "default_side": "groom",
        "contacts": list(contacts), "guests": [{"name": "Chaya Chooser"}],
        **({"preferred_channel": preferred} if preferred else {}),
    }
    made = person.post("/api/households", json=body)
    assert made.status_code == 201, made.text
    household = SimpleNamespace(id=made.json()["id"])
    invited = person.post(f"{base(household)}/invitations", json={"ceremony_id": str(ceremony_id("reception"))})
    assert invited.status_code == 201, invited.text
    return household


def phone(number, *apps):
    return {"kind": "phone", "value": number, "apps": list(apps)}


def offered(composed):
    return [(c["kind"], c["value"], c["apps"]) for c in composed["contacts"]]


def test_only_contacts_a_channel_can_use_are_offered_and_the_preferred_one_comes_first(who):
    boss = who("super-admin")
    household = family(
        boss, phone("98450 22221"), phone("98450 22222", "whatsapp", "signal"), phone("98450 22223", "telegram"),
        {"kind": "email", "value": "chooser@example.test"}, preferred="signal",
    )

    composed = preview(boss, household).json()

    assert offered(composed) == [
        ("email", "chooser@example.test", []),
        ("phone", "+919845022222", ["whatsapp", "signal"]),
        ("phone", "+919845022223", ["telegram"]),
    ]
    assert composed["preferred"] == {"channel": "signal", "contact_id": composed["contacts"][1]["id"]}


@pytest.mark.parametrize("preferred", [None, "post"])
def test_without_a_usable_preferred_channel_the_first_offered_is_suggested(who, preferred):
    boss = who("super-admin")
    household = family(boss, phone("98450 22224", "telegram"), preferred=preferred)

    composed = preview(boss, household).json()

    assert composed["preferred"] == {"channel": "telegram", "contact_id": composed["contacts"][0]["id"]}


def test_a_household_reachable_only_on_a_phone_app_can_be_messaged(who):
    boss = who("super-admin")

    assert compose(boss, family(boss, phone("98450 22225", "whatsapp"))).status_code == 200


def test_a_phone_marked_with_no_app_cannot_be_messaged(who):
    boss = who("super-admin")
    household = family(boss, phone("98450 22226"))

    for response in (preview(boss, household), compose(boss, household)):
        assert (response.status_code, response.json()) == (409, {"error": "not_reachable"})


def test_outside_production_no_phone_number_is_given_for_a_link(who):
    boss = who("super-admin")
    composed = preview(boss, family(boss, phone("98450 22227", "whatsapp"))).json()

    assert composed["test_mode"] is True
    assert [c["link_number"] for c in composed["contacts"]] == [None]


def test_in_production_the_phone_number_is_given_for_a_link(monkeypatch, make_client, who):
    from wedding_api import app as app_module

    household = family(who("super-admin"), phone("98450 22228", "whatsapp"))
    # only the dispatch routes are told they run in production: the rest keeps the fake providers
    build = app_module.dispatch_router
    monkeypatch.setattr(
        app_module, "dispatch_router",
        lambda engine, links, clock, settings, storage: build(engine, links, clock, replace(settings, app_env="production"), storage),
    )
    live = make_client()
    sign_in_as(live, "super-admin")

    composed = preview(live, household).json()

    assert composed["test_mode"] is False
    assert [c["link_number"] for c in composed["contacts"]] == ["+919845022228"]


@pytest.mark.parametrize("channel, with_contact", [("whatsapp", True), ("signal", True), ("signal", False), ("telegram", False)])
def test_a_phone_app_send_records_its_channel_contact_language_and_version(who, channel, with_contact):
    boss = who("super-admin")
    household = family(boss, phone("98450 22229", "whatsapp", "signal", "telegram"))
    composed = compose(boss, household, language="kn").json()

    made = tap(boss, composed, household, channel=channel, contact_id=composed["contacts"][0]["id"] if with_contact else None)

    assert made.status_code == 201, made.text
    [dispatch] = history(boss, household)["dispatches"]
    assert (dispatch["channel"], dispatch["mode"], dispatch["language"], dispatch["contact_kind"]) == (
        channel, "personal", "kn", "phone" if with_contact else None,
    )


@pytest.mark.parametrize(
    "channel, contact, fields",
    [
        ("post_courier", "phone", {"channel": "invalid_channel"}),
        ("email", "phone", {"contact_id": "invalid_contact"}),
        ("signal", "phone", {"contact_id": "invalid_contact"}),  # not marked with Signal
        ("signal", None, {"channel": "invalid_channel"}),  # the Household has no Signal number at all
        ("telegram", None, {"channel": "invalid_channel"}),
        ("whatsapp", None, {"contact_id": "invalid_contact"}),
        ("whatsapp", "elsewhere", {"contact_id": "invalid_contact"}),
    ],
)
def test_a_channel_the_household_cannot_be_reached_on_is_refused(who, channel, contact, fields):
    boss = who("super-admin")
    household = family(boss, phone("98450 22230", "whatsapp"))
    composed = preview(boss, household).json()
    other = preview(boss, family(boss, phone("98450 22231", "whatsapp"))).json()
    ids = {"phone": composed["contacts"][0]["id"], "elsewhere": other["contacts"][0]["id"], None: None}

    response = tap(boss, composed, household, channel=channel, contact_id=ids[contact])

    assert (response.status_code, response.json()) == (422, {"error": "invalid_request", "fields": fields})
    assert history(boss, household)["dispatches"] == []


def test_a_whatsapp_send_leaves_no_phone_message_or_token_in_a_log_line(who):
    lines = []
    with logs.watch(lambda line: lines.append(json.dumps(line))):
        boss = who("super-admin")
        composed = compose(boss, KNOWN).json()
        number = next(c for c in composed["contacts"] if "whatsapp" in c["apps"])
        made = tap(boss, composed, KNOWN, channel="whatsapp", contact_id=number["id"])
        assert made.status_code == 201, made.text
    written = "\n".join(lines)
    token = composed["household_link"].split("#")[1]
    for secret in (number["value"], number["value"].removeprefix("+91"), KNOWN_SEED_GUEST["name"], token, composed["subject"]):
        assert secret not in written
    assert '"channel": "whatsapp"' in written
