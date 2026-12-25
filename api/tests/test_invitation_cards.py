"""Ceremony Assets in the Invitation (Spec 4.4, #216), over the HTTP API: the Hero Asset and each
Ceremony's card, the Household's "each Ceremony's card separately" switch, and what each Dispatch
records as attached or linked. The seed marks its two cards (Muhurtham, Reception) Shared by default."""

import json
import uuid

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from conftest import query
from test_dispatch_api import FORBIDDEN, MINE, NOT_FOUND, base, compose, history, preview, tap, who, sender  # noqa: F401
from wedding_api import logs
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import SEED_NAMESPACE


def asset(key):
    return str(uuid.uuid5(SEED_NAMESPACE, f"ceremony-asset:{key}"))


def switch(person, on, household=MINE):
    return person.put(f"{base(household)}/invitation/cards", json={"send_each_ceremony_asset": on})


def invite(who, key, household=MINE):
    response = who("admin-1").post(f"{base(household)}/invitations", json={"ceremony_id": str(ceremony_id(key))})
    assert response.status_code in (200, 201), response.text


def only(who, *keys, household=MINE):
    """Invite the Household to exactly these Ceremonies."""
    admin = who("admin-1")
    for key in keys:
        invite(who, key, household)
    wanted = {str(ceremony_id(k)) for k in keys}
    for ceremony in preview(admin, household).json()["ceremonies"]:
        if ceremony["id"] not in wanted:
            assert admin.post(f"{base(household)}/invitations/{ceremony['id']}/end", json={}).status_code == 200


def test_the_hero_asset_is_the_first_invited_ceremonys_card_linked_in_the_message(sender, who):
    only(who, "muhurtham", "reception")

    message = compose(sender).json()

    [card] = message["assets"]
    assert message["send_each_ceremony_asset"] is False and message["missing_cards"] == []
    assert (card["id"], card["ceremony_id"], card["content_type"]) == (asset("muhurtham-card"), str(ceremony_id("muhurtham")), "image/png")
    assert card["file_name"].endswith(".png")
    assert card["address"] in message["text"] and card["address"] not in message["text_without_cards"]
    assert message["household_link"] in message["text_without_cards"]


def test_each_ceremonys_card_goes_for_a_household_so_marked_only_for_its_own_ceremonies(sender, who):
    only(who, "muhurtham", "reception", "haldi")  # no card is set for the Haldi
    assert switch(sender, True).status_code == 200

    message = preview(sender).json()

    assert message["send_each_ceremony_asset"] is True
    assert {c["id"] for c in message["assets"]} == {asset("muhurtham-card"), asset("reception-card")}
    assert all(c["address"] in message["text"] for c in message["assets"])
    assert message["missing_cards"] == ["Haldi"]

    only(who, "reception")
    assert [c["id"] for c in preview(sender).json()["assets"]] == [asset("reception-card")]


def test_the_card_follows_the_language_of_the_message(sender, who, dev_db):
    only(who, "reception")
    query(
        dev_db,
        "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes,"
        " original_file_name, uploaded_by, language, shared_by_default)"
        " SELECT '11111111-1111-4111-8111-111111111111', ceremony_id, kind, 'kn', status, 'ceremony-assets/kn/card.png',"
        " content_type, size_bytes, 'card.png', uploaded_by, 'kn', true FROM ceremony_assets"
        f" WHERE id = '{asset('reception-card')}' RETURNING 1",
    )

    assert preview(sender, language="kn").json()["assets"][0]["id"] == "11111111-1111-4111-8111-111111111111"
    assert preview(sender, language="ta").json()["assets"][0]["id"] == asset("reception-card")


def test_a_household_with_no_hero_asset_still_sends_text_and_link_and_is_told(sender, who):
    only(who, "haldi")

    message = compose(sender).json()

    assert message["assets"] == [] and message["missing_cards"] == ["Haldi"]
    assert message["household_link"] in message["text"] and message["text"] == message["text_without_cards"]
    assert tap(sender, message).status_code == 201


def test_the_switch_is_remembered_on_the_household_and_kept_in_its_history(sender, who):
    assert switch(sender, True).json() == {"send_each_ceremony_asset": True}
    switch(sender, True)

    admin = who("admin-1")
    assert admin.get(base(MINE)).json()["send_each_ceremony_asset"] is True
    assert history(sender)["send_each_ceremony_asset"] is True
    [entry] = [e for e in admin.get(f"{base(MINE)}/history").json()["entries"] if "send_each_ceremony_asset" in e["changes"]]
    assert entry["changes"]["send_each_ceremony_asset"] == {"old": False, "new": True}


@pytest.mark.parametrize("body", [{}, {"send_each_ceremony_asset": "yes"}, {"send_each_ceremony_asset": True, "name": "X"}])
def test_the_switch_takes_only_a_yes_or_no(sender, body):
    response = sender.put(f"{base(MINE)}/invitation/cards", json=body)

    assert response.status_code == 422, response.text
    assert history(sender)["send_each_ceremony_asset"] is False


def test_the_switch_is_refused_outside_reach_for_a_proposed_household_and_to_others(who, make_client, dev_db):
    assert switch(who("inviter-3"), True).json() == NOT_FOUND
    coordinator = switch(who("coordinator-1"), True)
    assert (coordinator.status_code, coordinator.json()) == (403, FORBIDDEN)
    assert switch(make_client(), True).status_code == 401
    query(dev_db, f"UPDATE households SET planning_status = 'proposed' WHERE id = '{MINE.id}' RETURNING 1")
    assert switch(who("super-admin"), True).status_code == 404
    assert query(dev_db, f"SELECT send_each_ceremony_asset FROM households WHERE id = '{MINE.id}'") == [(False,)]


@pytest.mark.parametrize("how", ["attached", "linked"])
def test_a_dispatch_records_each_asset_sent_and_how(sender, who, how):
    only(who, "muhurtham", "reception")
    switch(sender, True)
    message = compose(sender).json()

    made = tap(sender, message, assets=[{"id": c["id"], "how": how} for c in message["assets"]])

    assert made.status_code == 201, made.text
    [dispatch] = history(sender)["dispatches"]
    assert {(a["id"], a["how"]) for a in dispatch["assets"]} == {(asset("muhurtham-card"), how), (asset("reception-card"), how)}


@pytest.mark.parametrize(
    "assets",
    [
        [{"id": "6f0c0b9e-0000-4000-8000-000000000000", "how": "linked"}],
        [{"id": "RECEPTION", "how": "posted"}],
        [{"id": "RECEPTION"}],
        "reception",
    ],
)
def test_an_asset_that_does_not_fit_is_refused_by_field(sender, who, assets):
    only(who, "muhurtham")
    if isinstance(assets, list):
        assets = [{**a, "id": asset("reception-card") if a["id"] == "RECEPTION" else a["id"]} for a in assets]

    response = tap(sender, preview(sender).json(), assets=assets)

    assert (response.status_code, response.json()) == (422, {"error": "invalid_request", "fields": {"assets": "invalid_assets"}})
    assert history(sender)["dispatches"] == []


def test_an_asset_of_a_ceremony_the_household_is_not_invited_to_cannot_be_recorded(sender, who):
    only(who, "muhurtham")

    response = tap(sender, preview(sender).json(), assets=[{"id": asset("reception-card"), "how": "linked"}])

    assert response.status_code == 422, response.text


def test_no_log_line_holds_an_asset_address(sender, who):
    only(who, "reception")
    lines = []
    with logs.watch(lambda line: lines.append(json.dumps(line))):
        switch(sender, True)
        message = compose(sender).json()
        tap(sender, message, assets=[{"id": message["assets"][0]["id"], "how": "attached"}])
    written = "\n".join(lines)

    assert message["assets"][0]["address"] not in written and "ceremony-assets" not in written
