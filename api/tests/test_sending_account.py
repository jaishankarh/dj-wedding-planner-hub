"""The Sending Account (Spec 4.5, #183, ADR-029): the one way the app sends email, chosen on Settings → Email,
through the HTTP API against a real PostgreSQL with the seed wedding and the fake senders."""

import ast
import json
import pathlib

import pytest

from conftest import query, role_url, roles_env
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, ops, permissions
from wedding_api.db import create_engine
from wedding_api.providers import ProviderError, SentEmail
from wedding_api.providers.staging_guard import AllowListEmailSender
from wedding_api.seed_data import KNOWN_SEED_STAFF, seed_email
from wedding_api.sending_account import PlainMessage, SendingAccount

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
SETTINGS = "/api/settings/sending-account"
SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "wedding_api"


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def connect_gmail(client, state="connected"):
    return client.post("/api/dev/gmail-connection", json={"state": state, "address": "wedding.dev@gmail.invalid"})


def emails(db):
    return query(db, "SELECT stream, priority, sending_account, provider, status, error_code, origin FROM emails ORDER BY seq")


# ---- Settings → Email: see and choose ---------------------------------------------------------


def test_a_fresh_migrate_has_the_default_sending_account_row(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT chosen_account, daily_budget, gmail_state FROM sending_account_settings") == [
        ("wedding_domain", 400, "not_connected")
    ]


def test_the_super_admin_sees_the_choice_and_each_accounts_readiness(boss):
    body = boss.get(SETTINGS).json()

    assert body["account"] == "wedding_domain"
    accounts = {a["id"]: a for a in body["accounts"]}
    assert accounts["wedding_domain"]["ready"] is True and accounts["wedding_domain"]["label"] == "Wedding domain"
    assert accounts["gmail"]["ready"] is False and accounts["gmail"]["state"] == "not_connected"
    assert accounts["gmail"]["address"] is None


@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_anyone_else_is_refused_with_the_fixed_body_and_nothing_changes(make_client, boss, key):
    other = signed_in(make_client, key)

    assert (other.get(SETTINGS).status_code, other.get(SETTINGS).json()) == (403, FORBIDDEN)
    put = other.put(SETTINGS, json={"account": "wedding_domain"})
    assert (put.status_code, put.json()) == (403, FORBIDDEN)
    assert boss.get("/api/settings/history").json()["changes"] == []


def test_nobody_signed_in_gets_a_bare_401(client):
    assert client.get(SETTINGS).status_code == 401
    assert client.put(SETTINGS, json={"account": "gmail"}).status_code == 401


def test_choosing_gmail_before_it_is_connected_is_refused_with_the_rule_named(boss):
    refused = boss.put(SETTINGS, json={"account": "gmail"})

    assert refused.status_code == 422 and refused.json() == {"error": "gmail_not_connected"}
    assert boss.get(SETTINGS).json()["account"] == "wedding_domain"
    assert boss.get("/api/settings/history").json()["changes"] == []


def test_choosing_an_unknown_account_is_refused(boss):
    refused = boss.put(SETTINGS, json={"account": "carrier-pigeon"})

    assert refused.status_code == 422 and refused.json() == {"error": "unknown_sending_account"}


def test_a_grant_that_google_refused_cannot_be_chosen_either(boss):
    connect_gmail(boss, "grant_refused")

    assert boss.put(SETTINGS, json={"account": "gmail"}).json() == {"error": "gmail_not_connected"}


def test_once_gmail_is_connected_it_can_be_chosen_and_every_change_is_in_the_history(boss):
    connect_gmail(boss)
    assert boss.get(SETTINGS).json()["accounts"][1] == {
        "id": "gmail", "label": "Gmail account", "ready": True, "state": "connected", "address": "wedding.dev@gmail.invalid",
    }

    chosen = boss.put(SETTINGS, json={"account": "gmail"})
    boss.put(SETTINGS, json={"account": "gmail"})  # no change, no entry
    boss.put(SETTINGS, json={"account": "wedding_domain"})

    assert chosen.status_code == 200 and chosen.json()["account"] == "gmail"
    changes = boss.get("/api/settings/history").json()["changes"]
    assert [(c["setting"], c["old"], c["new"]) for c in changes] == [
        ("sending_account", "gmail", "wedding_domain"),
        ("sending_account", "wedding_domain", "gmail"),
    ]
    assert all(c["by"] == KNOWN_SEED_STAFF["name"] and c["at"] and c["setting_label"] == "Sending Account" for c in changes)


# ---- Every email goes through submit and is recorded ------------------------------------------


def test_a_sign_in_code_is_recorded_with_its_stream_and_the_wedding_domain_account(client, dev_db):
    sign_in_as(client, "super-admin")

    [(stream, priority, account, provider, status, error_code, origin), *_] = emails(dev_db)
    assert (stream, priority, account, provider, status, error_code, origin) == (
        "codes", "code", "wedding_domain", "fake", "handed_over", None, "sign_in_code",
    )
    assert query(dev_db, "SELECT count(*) FROM emails WHERE handed_over_at IS NOT NULL AND provider_message_id IS NOT NULL") == [(1,)]


def test_after_the_switch_the_next_email_is_sent_and_recorded_as_gmail_and_shows_in_the_dev_outbox(make_client, boss, dev_db):
    connect_gmail(boss)
    before = outbox(boss, KNOWN_SEED_STAFF["email"])
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200

    other = signed_in(make_client, "admin-1")  # the sign-in code is the next email, now from Gmail

    [message] = outbox(other, seed_email("admin-1"))
    assert message["provider"] == "fake-gmail" and message["from"] == "wedding.dev@gmail.invalid"
    assert [m["provider"] for m in before] == ["fake"]  # what went before stays as it was
    assert emails(dev_db)[-1][:5] == ("codes", "code", "gmail", "fake-gmail", "handed_over")


def test_the_welcome_email_goes_through_submit_with_the_updates_stream(boss, dev_db):
    added = boss.post("/api/people", json={"name": "Welcome Tester", "email": "welcome.tester@seed.invalid", "role": "coordinator"})

    assert added.status_code == 201 and added.json()["welcome_sent"] is True
    assert emails(dev_db)[-1] == ("updates", "normal", "wedding_domain", "fake", "handed_over", None, "welcome_email")


def test_a_refused_send_is_recorded_as_failed_with_an_error_code_and_nothing_raised(dev_db, tmp_path):
    from wedding_api.providers.fake import FakeEmailSender

    engine = create_engine(role_url(dev_db, "wedding_app"))
    guarded = AllowListEmailSender(FakeEmailSender(tmp_path), ["family@example.org"])
    sending = SendingAccount(engine, {"wedding_domain": guarded, "gmail": None})

    record = sending.submit("updates", "stranger@realdomain.com", PlainMessage("Hi", "x"), "normal", "welcome_email")

    assert (record.status, record.error_code, record.sending_account) == ("failed", "recipient_refused", "wedding_domain")
    assert emails(dev_db)[-1][4:6] == ("failed", "recipient_refused")
    assert guarded.provider == "fake"


def test_a_sender_that_is_not_there_fails_with_a_code_instead_of_sending(dev_db):
    engine = create_engine(role_url(dev_db, "wedding_app"))
    sending = SendingAccount(engine, {"wedding_domain": None, "gmail": None})

    record = sending.submit("codes", "x@seed.invalid", PlainMessage("Hi", "x"), "code", "sign_in_code")

    assert (record.status, record.error_code) == ("failed", "account_not_ready")


def test_an_unknown_stream_or_priority_is_a_programming_error(dev_db, tmp_path):
    from wedding_api.providers.fake import FakeEmailSender

    sending = SendingAccount(create_engine(role_url(dev_db, "wedding_app")), {"wedding_domain": FakeEmailSender(tmp_path), "gmail": None})

    with pytest.raises(ProviderError):
        sending.submit("newsletter", "x@seed.invalid", PlainMessage("Hi", "x"), "normal", "welcome_email")
    with pytest.raises(ValueError):
        sending.submit("codes", "x@seed.invalid", PlainMessage("Hi", "x"), "urgent", "sign_in_code")


def test_logs_carry_email_ids_stream_account_status_and_codes_never_the_address(client, dev_db):
    with logs.capture() as lines:
        sign_in_as(client, "super-admin")

    handed = [line for line in lines if line["event"] == "email handed over"]
    assert handed and handed[0]["stream"] == "codes" and handed[0]["account"] == "wedding_domain"
    assert handed[0]["email_status"] == "handed_over" and handed[0]["email"]
    assert KNOWN_SEED_STAFF["email"] not in json.dumps(lines)


def test_a_failed_send_is_logged_with_its_code_only(dev_db, tmp_path):
    from wedding_api.providers.fake import FakeEmailSender

    sending = SendingAccount(
        create_engine(role_url(dev_db, "wedding_app")),
        {"wedding_domain": AllowListEmailSender(FakeEmailSender(tmp_path), []), "gmail": None},
    )
    with logs.capture() as lines:
        sending.submit("codes", KNOWN_SEED_STAFF["email"], PlainMessage("Hi", "x"), "code", "sign_in_code")

    failed = [line for line in lines if line["event"] == "email not handed over"]
    assert failed and failed[0]["error_code"] == "recipient_refused" and failed[0]["email_status"] == "failed"
    assert KNOWN_SEED_STAFF["email"] not in json.dumps(lines)


# ---- Nothing else sends -----------------------------------------------------------------------

ALLOWED_TO_TOUCH_SENDERS = {"app.py", "dev_routes.py", "sending_account.py"}


def test_no_domain_code_calls_an_email_sender_directly():
    """Only the Sending Account module (and the wiring that builds it, and the dev outbox page) may touch a sender."""
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC)
        if relative.parts[0] in ("providers", "migrations") or relative.name in ALLOWED_TO_TOUCH_SENDERS:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and any(a.name in ("EmailSender", "FakeEmailSender", "SesEmailSender") for a in node.names):
                offenders.append(f"{relative}:{node.lineno} imports a sender")
            if isinstance(node, ast.Attribute) and node.attr in ("email", "gmail_email") and getattr(node.value, "id", "") == "providers":
                offenders.append(f"{relative}:{node.lineno} reads providers.{node.attr}")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "send":
                receiver = node.func.value
                if getattr(receiver, "id", "") in ("email", "sender", "gmail"):
                    offenders.append(f"{relative}:{node.lineno} calls {receiver.id}.send")
    assert offenders == []


def test_bulk_send_is_described_as_from_the_sending_account():
    assert "from the Sending Account" in permissions.REGISTRY["bulk_send"].description
    assert "wedding address" not in permissions.REGISTRY["bulk_send"].description


def test_the_message_parameter_is_a_plain_message_for_now(dev_db):
    sending = SendingAccount(create_engine(role_url(dev_db, "wedding_app")), {"wedding_domain": None, "gmail": None})

    with pytest.raises(TypeError):
        sending.submit("codes", "x@seed.invalid", "just a string", "code", "sign_in_code")  # a message reference comes with the Email Queue
