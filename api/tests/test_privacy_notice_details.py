"""Privacy Notice details (Spec 4.1, #208): the Super Admin names the families, and every link's
notice shows those names without a new wording version or a re-ask."""

import json

import pytest

from staff_harness import accept_notice, clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import logs, ops
from wedding_api.seed_data import build_cast

CAST = build_cast()
ACCEPTED = CAST.households[0]  # accepted the current Privacy Notice in the seed
NAMES = "the Testwani and Placeholder families"
FALLBACK = "the families of the bride and the groom"


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


@pytest.fixture
def token(client):
    return client.app.state.links.issue(household=ACCEPTED.id)


def notice(client, token, language="en"):
    answer = client.get(f"/api/link/privacy-notice?lang={language}", headers={"X-Link-Token": token})
    assert answer.status_code == 200, answer.text
    return answer.json()


def words(shown):
    return json.dumps([shown["summary"], shown["more"]], ensure_ascii=False)


def test_the_notice_names_the_families_once_the_super_admin_sets_them_without_asking_again(boss, client, token):
    before = notice(client, token)
    assert FALLBACK in words(before)

    saved = boss.put("/api/settings", json={"families_names": f"  {NAMES} "})

    assert saved.status_code == 200, saved.text
    assert saved.json()["families_names"] == NAMES
    after = notice(client, token)
    assert f"on behalf of {NAMES}" in " ".join(after["summary"])
    assert FALLBACK not in words(after)
    assert (after["version"], after["accepted"], after["update"]) == (before["version"], True, False)
    assert client.get("/api/link/home", headers={"X-Link-Token": token}).status_code == 200


def test_the_names_are_shown_as_typed_in_every_language(boss, client, token):
    assert ops.main(["translate-catalogue"]) == 0  # the fake translator, as every deploy runs it
    boss.put("/api/settings", json={"families_names": NAMES})

    for language in ("en", "kn", "ta", "hi"):
        shown = notice(client, token, language)
        assert shown["language"] == language
        assert NAMES in words(shown)


def test_clearing_the_names_brings_the_fallback_back(boss, client, token):
    boss.put("/api/settings", json={"families_names": NAMES})

    cleared = boss.put("/api/settings", json={"families_names": "   "})

    assert cleared.status_code == 200 and cleared.json()["families_names"] is None
    assert FALLBACK in words(notice(client, token))


def test_other_changes_leave_the_names_alone(boss):
    boss.put("/api/settings", json={"families_names": NAMES})

    saved = boss.put("/api/settings", json={"size_cap": 10})

    assert saved.json()["families_names"] == NAMES


def test_each_change_is_in_the_settings_history_with_old_and_new(boss):
    for names in (NAMES, NAMES, "the Testwani family", ""):  # the second is no change
        boss.put("/api/settings", json={"families_names": names})

    changes = boss.get("/api/settings/history?setting=families_names").json()["changes"]

    assert [(c["old"], c["new"]) for c in changes] == [
        ("the Testwani family", None),
        (NAMES, "the Testwani family"),
        (None, NAMES),
    ]
    assert {c["setting_label"] for c in changes} == {"Families' names in the Privacy Notice"}


@pytest.mark.parametrize(
    ("value", "error"), [("x" * 121, "families_names_too_long"), (7, "invalid_request"), (["a"], "invalid_request")]
)
def test_an_unusable_value_is_refused_and_nothing_changes(boss, value, error):
    refused = boss.put("/api/settings", json={"families_names": value, "size_cap": 11})

    assert (refused.status_code, refused.json()) == (422, {"error": error})
    now = boss.get("/api/settings").json()
    assert (now["families_names"], now["size_cap"]) == (None, 8)


@pytest.mark.parametrize("key", ["admin-1", "admin-2", "inviter-1", "coordinator-1"])
def test_only_the_super_admin_can_read_or_set_the_names(make_client, boss, key):
    boss.put("/api/settings", json={"families_names": NAMES})
    person = signed_in(make_client, key)

    assert person.get("/api/settings").status_code == 403
    assert person.put("/api/settings", json={"families_names": "someone else"}).status_code == 403
    assert boss.get("/api/settings").json()["families_names"] == NAMES


def test_signed_out_callers_and_link_holders_cannot_set_the_names(client, token):
    headers = {"X-Link-Token": token}

    assert client.get("/api/settings", headers=headers).status_code == 401
    assert client.put("/api/settings", headers=headers, json={"families_names": "someone else"}).status_code == 401
    assert FALLBACK in words(notice(client, token))


def test_the_names_never_appear_in_a_log_line(boss, client, token):
    with logs.capture() as lines:
        boss.put("/api/settings", json={"families_names": NAMES})
        boss.put("/api/settings", json={"families_names": NAMES + "x" * 120})
        boss.get("/api/settings")
        boss.get("/api/settings/history")
        notice(client, token)
        accept_notice(client, token)
        boss.put("/api/settings", json={"families_names": ""})

    text = json.dumps(lines).lower()
    assert any(line["event"] == "settings changed" for line in lines)
    assert "testwani" not in text and "placeholder families" not in text
