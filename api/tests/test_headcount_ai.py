"""The AI suggestion beside a Headcount's baseline, through the HTTP API with the fake estimator
(Spec 6c.1, #310; ADR-018)."""

import json

import pytest

from conftest import query
from staff_harness import make_client, clock, client, dev_db, sign_in_as  # noqa: F401
from test_headcounts import (  # noqa: F401
    MARKER,
    WORDING_VERSION,
    add_item,
    admin,
    answer,
    boss,
    counted,
    proposal,
    signed_in,
)

from wedding_api import headcount_ai, logs
from wedding_api.seed_data import KNOWN_SEED_GUEST


def estimator(who):
    return who.app.state.providers.headcount_estimator.inner  # the fake, inside the logging wrapper


def test_the_suggestion_sits_beside_the_baseline(admin, counted):
    found = proposal(admin, add_item(admin, counted["ceremony"]))

    assert (found["expected"], found["ai"]) == (
        7, {"number": 7, "explanation": "Stand-in suggestion: 5 attending, plus about half of the 4 not yet answered."}
    )


def test_the_numbers_can_be_read_without_waiting_for_the_model(admin, counted):
    item = add_item(admin, counted["ceremony"])

    quick = admin.get(f"/api/headcount-items/{item['id']}/proposal", params={"ai": "false"})

    assert quick.status_code == 200 and quick.json()["ai"] is None and quick.json()["expected"] == 7
    assert estimator(admin).calls() == []


def test_an_unavailable_estimator_leaves_the_baseline_and_says_why(admin, counted):
    item = add_item(admin, counted["ceremony"])
    estimator(admin).make_unavailable()

    found = proposal(admin, item)

    assert (found["expected"], found["ai"]) == (7, {"unavailable": "throttled"})


def test_nothing_is_asked_when_everyone_has_answered_or_no_one_is_invited(admin, boss):
    from test_headcounts import new_ceremony

    found = proposal(admin, add_item(admin, new_ceremony(boss)))

    assert found["ai"] is None and estimator(admin).calls() == []


def test_the_request_holds_only_allow_listed_counts(admin, boss, counted, dev_db):
    # The Known Seed Guest is invited too, with a home city and a Health Note.
    [(household, name, city)] = query(
        dev_db,
        "SELECT h.id, g.name, h.home_city FROM guests g JOIN households h ON h.id = g.household_id"
        f" WHERE g.name = '{KNOWN_SEED_GUEST['name']}'",
    )
    invited = boss.post(f"/api/households/{household}/invitations", json={"ceremony_id": counted["ceremony"]})
    assert invited.status_code in (201, 409), invited.text
    query(dev_db, f"UPDATE households SET home_city = 'Puttur Village' WHERE id = '{household}'")
    noted = boss.put(
        f"/api/guests/{counted['guests']['C1']}/health-note",
        json={"conditions": ["diabetic", "other"], "note": MARKER,
              "consent": {"given_by_guest_id": counted["guests"]["C1"], "as": "self", "wording_version": WORDING_VERSION}},
    )
    assert noted.status_code == 204, noted.text
    item = add_item(admin, counted["ceremony"])

    found = proposal(admin, item)

    [call] = estimator(admin).calls()
    sent = call["aggregates"]
    assert call["allow_fallback"] is False
    assert headcount_ai.allow_listed(sent) == sent
    text = json.dumps(sent)
    ids = [r[0] for r in query(dev_db, "SELECT id FROM guests UNION SELECT id FROM households UNION SELECT id FROM ceremonies UNION SELECT id FROM users")]
    assert not any(str(i) in text or i.hex in text for i in ids)
    contacts = [KNOWN_SEED_GUEST[key] for key in ("email", "phone", "address")]
    for secret in (name, *name.split(), "Puttur Village", city, *contacts, MARKER, "diabetic", "Count"):
        assert not secret or secret.casefold() not in text.casefold(), secret
    assert MARKER not in json.dumps(found) and "diabetic" not in json.dumps(found)


def test_the_route_logs_neither_the_request_nor_the_answer(admin, counted):
    item = add_item(admin, counted["ceremony"])
    lines = []

    with logs.watch(lines.append):
        proposal(admin, item)

    [said] = [line for line in lines if line["event"] == "headcount estimate"]
    assert (said["provider"], said["outcome"], said["cache_hit"]) == ("fake", "ok", False)
    text = json.dumps(lines)
    assert "Stand-in" not in text and "buckets" not in text and "days_to" not in text


# ---- the Super Admin's fallback switch --------------------------------------------------------------


def settings(who):
    return who.get("/api/settings/headcounts").json()


def test_the_fallback_is_off_until_the_super_admin_switches_it_on(admin, boss, counted):
    item = add_item(admin, counted["ceremony"])
    assert settings(boss)["ai_fallback"] is False

    switched = boss.put("/api/settings/headcounts", json={"ai_fallback": True})

    assert switched.status_code == 200 and switched.json()["ai_fallback"] is True, switched.text
    proposal(admin, item)
    assert estimator(admin).calls()[-1]["allow_fallback"] is True
    [change] = boss.get("/api/settings/history", params={"setting": "ai_fallback"}).json()["changes"]
    assert (change["old"], change["new"]) == ("off", "on")
    assert change["setting_label"] == "Headcount AI: fallback outside India"


@pytest.mark.parametrize("body", [{"ai_fallback": True}, {"ai_fallback": False, "local_silent": 10}])
def test_only_the_super_admin_touches_the_switch(admin, boss, body):
    before = settings(boss)

    refused = admin.put("/api/settings/headcounts", json=body)

    assert refused.status_code == 403
    assert settings(boss) == before


def test_the_switch_is_on_or_off(boss):
    refused = boss.put("/api/settings/headcounts", json={"ai_fallback": "yes", "local_silent": 10})

    assert refused.status_code == 422 and refused.json()["fields"] == {"ai_fallback": "invalid"}
    assert (settings(boss)["ai_fallback"], settings(boss)["local_silent"]) == (False, 60)
