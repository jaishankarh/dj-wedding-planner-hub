"""Connect Gmail and the Gmail account as a Sending Account (Spec 4.5, #188; ADR-029): through the HTTP API on a
real PostgreSQL with the seed wedding, against the fake Google OAuth endpoint and the `fake-gmail` sender."""

import json
import pathlib
from urllib.parse import parse_qs, urlparse

import pytest

from conftest import query
from staff_harness import client, clock, connect_gmail, dev_db, make_client, outbox, refuse_gmail_grant, sign_in_as  # noqa: F401
from wedding_api import logs, ops
from wedding_api.seed_data import seed_email

SETTINGS = "/api/settings/sending-account"
CONNECT = "/api/settings/sending-account/gmail/connect"
DISCONNECT = "/api/settings/sending-account/gmail"
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
ADDRESS = "wedding.dev@gmail.invalid"


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def gmail_overview(boss):
    return {a["id"]: a for a in boss.get(SETTINGS).json()["accounts"]}["gmail"]


def stored_refresh_token(tmp_path):
    path = tmp_path / "fakes" / "gmail" / "refresh-token"
    return path.read_text() if path.exists() else None


# ---- Connect, choose, send, disconnect ---------------------------------------------------------


def test_connect_choose_gmail_send_a_sign_in_code_and_disconnect(boss, make_client, dev_db):
    assert connect_gmail(boss).endswith("/settings/email?gmail=connected")
    assert gmail_overview(boss)["state"] == "connected" and gmail_overview(boss)["address"] == ADDRESS
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200

    other = make_client()
    assert other.post("/api/auth/code", json={"email": seed_email("admin-1")}).status_code == 200
    assert outbox(other, seed_email("admin-1"))[-1]["provider"] == "fake-gmail"
    assert query(dev_db, "SELECT sending_account, provider, status FROM emails ORDER BY seq DESC LIMIT 1") == [("gmail", "fake-gmail", "handed_over")]

    assert boss.delete(DISCONNECT).status_code == 200
    overview = boss.get(SETTINGS).json()
    assert overview["account"] == "wedding_domain"
    assert gmail_overview(boss)["state"] == "not_connected" and gmail_overview(boss)["address"] is None
    assert boss.get("/api/settings/history").json()["changes"][0]["new"] == "wedding_domain"


def test_only_gmail_send_is_ever_requested_with_offline_access_and_a_pkce_challenge(boss):
    started = boss.post(CONNECT, json={"address": ADDRESS}).json()

    query_ = parse_qs(urlparse(started["authorization_url"]).query)
    assert query_["scope"] == ["https://www.googleapis.com/auth/gmail.send"]
    assert query_["access_type"] == ["offline"] and query_["prompt"] == ["consent"]
    assert query_["code_challenge_method"] == ["S256"] and len(query_["code_challenge"][0]) == 43
    assert query_["login_hint"] == [ADDRESS] and "code_verifier" not in query_


def test_a_wrong_state_is_refused_and_a_used_state_is_refused_the_second_time(boss):
    started = boss.post(CONNECT, json={"address": ADDRESS}).json()
    consent = boss.get(started["authorization_url"], follow_redirects=False).headers["location"]
    good = parse_qs(urlparse(consent).query)

    wrong = boss.get(f"/api/settings/sending-account/gmail/callback?code={good['code'][0]}&state=not-the-state", follow_redirects=False)
    assert wrong.headers["location"].endswith("/settings/email?gmail=invalid_state")
    assert gmail_overview(boss)["state"] == "not_connected"

    first = boss.get(consent, follow_redirects=False)
    assert first.headers["location"].endswith("gmail=connected")
    again = boss.get(consent, follow_redirects=False)
    assert again.headers["location"].endswith("gmail=invalid_state")


def test_a_state_started_by_someone_else_is_refused(boss, make_client):
    started = boss.post(CONNECT, json={"address": ADDRESS}).json()
    consent = boss.get(started["authorization_url"], follow_redirects=False).headers["location"]
    other = signed_in(make_client, "admin-1")

    assert other.get(consent, follow_redirects=False).status_code == 403
    assert gmail_overview(boss)["state"] == "not_connected"


def test_declining_on_googles_screen_leaves_gmail_not_connected(boss):
    started = boss.post(CONNECT, json={"address": "someone.deny@gmail.invalid"}).json()
    back = boss.get(boss.get(started["authorization_url"], follow_redirects=False).headers["location"], follow_redirects=False)

    assert back.headers["location"].endswith("/settings/email?gmail=denied")
    assert gmail_overview(boss)["state"] == "not_connected"


@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_only_the_super_admin_connects_disconnects_or_chooses(make_client, boss, key):
    other = signed_in(make_client, key)

    for response in (other.post(CONNECT, json={"address": ADDRESS}), other.delete(DISCONNECT), other.put(SETTINGS, json={"account": "gmail"})):
        assert (response.status_code, response.json()) == (403, FORBIDDEN)
    assert gmail_overview(boss)["state"] == "not_connected"


def test_nobody_signed_in_gets_a_401(client):
    assert client.post(CONNECT, json={"address": ADDRESS}).status_code == 401
    assert client.delete(DISCONNECT).status_code == 401
    assert client.get("/api/settings/sending-account/gmail/callback?code=x&state=y", follow_redirects=False).status_code == 401


def test_an_address_that_is_not_an_email_address_is_refused(boss):
    assert boss.post(CONNECT, json={"address": "not an address"}).status_code == 422


# ---- The refresh token lives only in the parameter store -----------------------------------------


def test_the_refresh_token_is_only_in_the_parameter_store(boss, dev_db, tmp_path, caplog, capsys):
    connect_gmail(boss)
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200
    token = stored_refresh_token(tmp_path)
    assert token and len(token) > 20

    responses = json.dumps([boss.get(SETTINGS).json(), boss.get("/api/settings/history").json(), boss.get("/api/email-queue/summary").json()])
    database = query(dev_db, "SELECT coalesce(string_agg(t::text, ' '), '') FROM (SELECT * FROM sending_account_settings) t")[0][0]
    everything = query(dev_db, "SELECT coalesce(string_agg(row_to_json(e)::text, ' '), '') FROM emails e")[0][0]
    logged = capsys.readouterr().out + caplog.text  # includes the test client's own request lines
    web = "".join(p.read_text() for p in (pathlib.Path(__file__).resolve().parents[2] / "web" / "src").glob("*.tsx"))
    for place in (responses, database, everything, logged, web):
        assert token not in place

    assert boss.delete(DISCONNECT).status_code == 200
    assert stored_refresh_token(tmp_path) is None


def test_no_log_line_holds_the_connected_address_or_a_code(boss, capsys, caplog):
    connect_gmail(boss)
    boss.delete(DISCONNECT)

    logged = " ".join(line for line in (capsys.readouterr().out + caplog.text).splitlines() if "httpx" not in line)  # the app's own lines
    assert ADDRESS not in logged and "fake-code" not in logged and "state=" not in logged


# ---- A refused grant -----------------------------------------------------------------------------


def test_a_refused_grant_marks_the_connection_holds_the_queue_and_reconnecting_releases_it(boss, make_client, dev_db, capsys):
    connect_gmail(boss)
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200
    refuse_gmail_grant(boss)

    # Google answers invalid_grant on the next send: the connection is marked, the failed send is recorded.
    first = make_client()
    first.post("/api/auth/code", json={"email": seed_email("admin-1")})
    assert gmail_overview(boss)["state"] == "grant_refused" and gmail_overview(boss)["ready"] is False
    assert boss.get("/api/email-queue/summary").json()["grant_state"] == "grant_refused"
    assert query(dev_db, "SELECT sending_account, status, error_code FROM emails ORDER BY seq DESC LIMIT 2") == [
        ("wedding_domain", "handed_over", None),
        ("gmail", "failed", "grant_refused"),
    ]  # the sign-in code went from the Wedding domain instead, so nobody is locked out

    # Gmail can't be chosen again until it is reconnected.
    boss.put(SETTINGS, json={"account": "wedding_domain"})
    assert boss.put(SETTINGS, json={"account": "gmail"}).json() == {"error": "gmail_not_connected"}

    connect_gmail(boss)
    assert gmail_overview(boss)["state"] == "connected"
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200


def test_the_refused_grant_event_is_raised_at_most_once_an_hour(boss, make_client, clock, caplog):
    connect_gmail(boss)
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200
    refuse_gmail_grant(boss)
    caplog.clear()

    def events():
        count = sum(1 for r in caplog.records if r.getMessage() == "email send failed")
        caplog.clear()
        return count

    person = make_client()
    person.post("/api/auth/code", json={"email": seed_email("admin-1")})
    assert events() == 1
    # Marked refused now: the next sign-in code falls back to the Wedding domain and Google isn't asked again.
    from datetime import timedelta

    clock.now += timedelta(minutes=30)
    person.post("/api/auth/code", json={"email": seed_email("admin-2")})
    assert events() == 0
    assert outbox(person, seed_email("admin-2"))[-1]["provider"] == "fake"

    # Reconnected and refused again after the hour: the event goes out again.
    connect_gmail(boss)
    refuse_gmail_grant(boss)
    clock.now += timedelta(hours=2)
    person.post("/api/auth/code", json={"email": seed_email("inviter-1")})
    assert events() == 1


def test_a_second_refusal_inside_the_hour_raises_nothing_more(boss, make_client, clock, caplog):
    connect_gmail(boss)
    sending = make_client().app.state.sending_account
    caplog.clear()

    sending.mark_grant_refused()
    sending.mark_grant_refused()

    assert sum(1 for r in caplog.records if r.getMessage() == "email send failed") == 1
    assert gmail_overview(boss)["state"] == "grant_refused"
