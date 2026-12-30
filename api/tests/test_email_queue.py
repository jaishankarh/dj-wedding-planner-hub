"""The Email Queue and the daily budget (Spec 4.5, #189): through the HTTP API and the worker's job entry
point (`wedding-ops send-queue`, which the ops function runs every 5 minutes), on a real PostgreSQL with the
seed wedding and the fake senders."""

import json
import threading
import uuid
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from conftest import query, role_url
from staff_harness import client, clock, connect_gmail, dev_db, make_client, outbox, refuse_gmail_grant, sign_in_as  # noqa: F401
from wedding_api import email_queue, logs, ops, ops_lambda
from wedding_api.db import create_engine
from wedding_api.sending_account import MessageRef, PlainMessage, SendingAccount, register_renderer
from wedding_api.seed_data import seed_email

SETTINGS = "/api/settings/sending-account"
BUDGET = "/api/settings/email-budget"
SUMMARY = "/api/email-queue/summary"
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
TOKEN = "SECRET-LINK-TOKEN-123"


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


@pytest.fixture
def sending(dev_db, tmp_path):
    """The Sending Account as the API builds it (the app role), with the fake senders the app uses."""
    from wedding_api.providers.fake import FakeEmailSender, FakeGmailSender

    senders = {"wedding_domain": FakeEmailSender(tmp_path / "fakes"), "gmail": FakeGmailSender(tmp_path / "fakes")}
    return SendingAccount(create_engine(role_url(dev_db, "wedding_app")), senders)


@pytest.fixture(autouse=True)
def real_time(clock):
    """The API's clock reads the wall clock here, so the worker (which uses it too) and the API agree on 'now'."""
    clock.now = datetime.now(UTC)


@pytest.fixture(autouse=True)
def link_renderer():
    """A kind whose message holds a Magic Link token once rendered: never before."""
    register_renderer("link-test", lambda conn, ref_id, context: PlainMessage("Your link", f"Open {context.app_origin or ''}/h#{TOKEN}-{ref_id}"))


def queue(sending, n, kind="link-test", stream="invites", to="guest{}@seed.invalid"):
    ids = []
    for i in range(n):
        ref = uuid.uuid4()
        ids.append(ref)
        record = sending.submit(stream, to.format(i), MessageRef(kind, ref), "normal", "test_message")
        assert record.status == "queued"
    return ids


def send_queue():
    assert ops.main(["send-queue"]) == 0


def statuses(db):
    return query(db, "SELECT origin, status FROM emails WHERE origin = 'test_message' ORDER BY seq")


def set_budget(boss, value):
    assert boss.put(BUDGET, json={"daily_budget": value}).status_code == 200


def gmail(boss, state="connected"):
    if state == "grant_refused":
        refuse_gmail_grant(boss)  # the worker's next Gmail send is refused, which marks the connection and holds the queue
    else:
        connect_gmail(boss)


# ---- What is stored: a reference, never a body or a token --------------------------------------


def test_a_queued_row_holds_a_message_reference_and_no_body_or_link_token(sending, dev_db):
    [ref] = queue(sending, 1)

    [row] = query(dev_db, "SELECT row_to_json(e)::text FROM emails e WHERE origin = 'test_message'")
    stored = json.loads(row[0])
    assert (stored["status"], stored["message_kind"], stored["message_id"]) == ("queued", "link-test", str(ref))
    assert TOKEN not in row[0]
    assert not {"body", "text", "html", "subject"} & set(stored)


def test_the_message_is_rendered_only_when_it_is_handed_over(sending, dev_db, make_client, boss):
    queue(sending, 1)
    assert outbox(boss, "guest0@seed.invalid") == []

    send_queue()

    [message] = outbox(boss, "guest0@seed.invalid")
    assert TOKEN in message["text"] and message["stream"] == "invites"
    assert statuses(dev_db) == [("test_message", "handed_over")]
    assert TOKEN not in query(dev_db, "SELECT string_agg(row_to_json(e)::text, '') FROM emails e")[0][0]


def test_the_welcome_email_is_a_queued_reference_rendered_by_its_kind(boss, dev_db):
    added = boss.post("/api/people", json={"name": "Welcome Tester", "email": "welcome.tester@seed.invalid", "role": "coordinator"})

    assert added.status_code == 201 and added.json()["welcome_sent"] is True
    row = query(dev_db, "SELECT message_kind, message_id IS NOT NULL, status FROM emails WHERE origin = 'welcome_email'")
    assert row == [("welcome", True, "handed_over")]
    assert "Welcome Tester" in outbox(boss, "welcome.tester@seed.invalid")[0]["text"]


# ---- The worker -------------------------------------------------------------------------------


def test_the_worker_hands_emails_over_oldest_first_on_the_wedding_domain_with_no_budget(sending, dev_db, boss):
    set_budget(boss, 1)
    queue(sending, 3)

    send_queue()

    assert statuses(dev_db) == [("test_message", "handed_over")] * 3
    assert [m["to"][0] for m in boss.get("/api/dev/outbox.json").json()["messages"] if m["stream"] == "invites"] == [
        "guest0@seed.invalid", "guest1@seed.invalid", "guest2@seed.invalid",
    ]


def test_the_worker_waits_a_tenth_of_a_second_after_each_email_on_the_wedding_domain(sending):
    queue(sending, 3)
    waits = []

    report = email_queue.run_once(sending, pause=waits.append)

    assert report["handed_over"] == 3 and waits == [0.1] * 3  # SES's 10 a second


def test_on_gmail_the_budget_holds_emails_back_but_a_sign_in_code_still_goes_at_once(sending, dev_db, boss, make_client):
    gmail(boss)
    set_budget(boss, 2)
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200
    queue(sending, 4)

    send_queue()
    assert [s for _, s in statuses(dev_db)] == ["handed_over", "handed_over", "queued", "queued"]

    other = make_client()  # the budget is used up, and the sign-in code still goes, and counts
    sign_in_as(other, "admin-1")
    assert outbox(other, seed_email("admin-1"))[0]["provider"] == "fake-gmail"
    send_queue()
    assert [s for _, s in statuses(dev_db)] == ["handed_over", "handed_over", "queued", "queued"]

    # as the 24-hour window frees (the code still counts), they go in order
    age = "UPDATE emails SET handed_over_at = now() - interval '25 hours' WHERE origin = 'test_message' AND status = 'handed_over'"
    query(dev_db, age)
    send_queue()
    assert [s for _, s in statuses(dev_db)] == ["handed_over"] * 3 + ["queued"]
    query(dev_db, age)
    send_queue()
    assert [s for _, s in statuses(dev_db)] == ["handed_over"] * 4
    order = [m["to"][0] for m in boss.get("/api/dev/outbox.json").json()["messages"] if m["stream"] == "invites"]
    assert order == [f"guest{i}@seed.invalid" for i in range(4)]


def test_a_switch_of_sending_account_applies_to_everything_not_yet_handed_over(sending, dev_db, boss):
    queue(sending, 2)  # queued while the Wedding domain is chosen
    gmail(boss)
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200

    send_queue()

    assert query(dev_db, "SELECT sending_account, provider, status FROM emails WHERE origin = 'test_message'") == [("gmail", "fake-gmail", "handed_over")] * 2


def test_a_grant_refused_on_gmail_holds_the_queue_and_reconnecting_releases_it(sending, dev_db, boss):
    gmail(boss)
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200
    queue(sending, 2)
    gmail(boss, "grant_refused")

    send_queue()
    assert [s for _, s in statuses(dev_db)] == ["queued", "queued"]
    assert boss.get(SUMMARY).json()["grant_state"] == "grant_refused"

    gmail(boss)
    send_queue()
    assert [s for _, s in statuses(dev_db)] == ["handed_over", "handed_over"]


def test_two_overlapping_runs_never_hand_the_same_email_over_twice(sending, dev_db, boss):
    queue(sending, 5)
    engine = create_engine(role_url(dev_db, "wedding_migrator"))
    reports = []

    def run():
        reports.append(email_queue.run_once(SendingAccount(engine, sending._senders)))

    held = engine.connect()  # another run is in progress
    held.execute(sa.text("SELECT pg_advisory_lock(:k)"), {"k": email_queue.LOCK_KEY})
    run()
    assert reports[-1]["result"] == "busy" and statuses(dev_db) == [("test_message", "queued")] * 5
    held.execute(sa.text("SELECT pg_advisory_unlock(:k)"), {"k": email_queue.LOCK_KEY})
    held.close()

    threads = [threading.Thread(target=run) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert statuses(dev_db) == [("test_message", "handed_over")] * 5
    assert len([m for m in boss.get("/api/dev/outbox.json").json()["messages"] if m["stream"] == "invites"]) == 5


def test_a_kind_with_nothing_left_to_send_is_cancelled_and_an_unknown_kind_fails(sending, dev_db):
    register_renderer("gone-test", lambda conn, ref_id, context: None)
    queue(sending, 1, kind="gone-test")
    queue(sending, 1, kind="no-such-kind")

    send_queue()

    assert query(dev_db, "SELECT message_kind, status, error_code FROM emails WHERE origin = 'test_message' ORDER BY seq") == [
        ("gone-test", "cancelled", None), ("no-such-kind", "failed", "no_renderer"),
    ]


def test_the_ops_function_runs_the_worker_and_logs_carry_counts_never_addresses(sending, dev_db):
    queue(sending, 2)
    engine = create_engine(role_url(dev_db, "wedding_migrator"))

    with logs.capture() as lines:
        report = email_queue.run_once(SendingAccount(engine, sending._senders))
        assert ops_lambda.handler({"command": "send-queue"})["command"] == "send-queue"

    assert report["handed_over"] == 2 and report["result"] == "ran"
    text = json.dumps(lines)
    assert "guest0@seed.invalid" not in text and TOKEN not in text
    assert any(line["event"] == "email queue run" and line.get("count") == 2 for line in lines)


# ---- The daily budget -------------------------------------------------------------------------


def test_only_the_super_admin_changes_the_budget_and_it_lands_in_the_settings_history(boss, make_client):
    other = signed_in(make_client, "admin-1")
    assert (other.put(BUDGET, json={"daily_budget": 10}).status_code, other.put(BUDGET, json={"daily_budget": 10}).json()) == (403, FORBIDDEN)

    assert boss.get(SETTINGS).json()["daily_budget"] == 400
    assert boss.put(BUDGET, json={"daily_budget": 250}).json()["daily_budget"] == 250
    boss.put(BUDGET, json={"daily_budget": 250})  # no change, no entry

    [change] = boss.get("/api/settings/history").json()["changes"]
    assert (change["setting"], change["old"], change["new"], change["setting_label"]) == ("daily_budget", 400, 250, "Daily email budget")


@pytest.mark.parametrize("value", [0, 2001, -1, "5", True, 1.5, None])
def test_a_budget_outside_1_to_2000_is_refused_and_nothing_changes(boss, value):
    refused = boss.put(BUDGET, json={"daily_budget": value})

    assert refused.status_code == 422
    assert boss.get(SETTINGS).json()["daily_budget"] == 400


def test_nobody_signed_in_gets_a_bare_401_on_the_queue_routes(client):
    assert client.put(BUDGET, json={"daily_budget": 5}).status_code == 401
    assert client.get(SUMMARY).status_code == 401


# ---- The queue summary ------------------------------------------------------------------------


def test_the_summary_is_counts_only_and_says_when_the_queue_is_expected_to_empty(sending, dev_db, boss, clock):
    gmail(boss)
    set_budget(boss, 2)
    assert boss.put(SETTINGS, json={"account": "gmail"}).status_code == 200
    queue(sending, 5)
    send_queue()
    clock.advance(minutes=1)  # the API's clock stands still in tests; the worker's did not

    summary = boss.get(SUMMARY).json()

    assert set(summary) == {
        "account", "grant_state", "daily_budget", "used_24h", "waiting", "oldest_queued_at", "going_next_24h", "expected_empty_at",
    }
    assert (summary["account"], summary["waiting"], summary["daily_budget"], summary["used_24h"]) == ("gmail", 3, 2, 2)
    assert summary["going_next_24h"] == 2 and summary["expected_empty_at"] and summary["oldest_queued_at"]
    text = json.dumps(summary)
    assert "guest" not in text and TOKEN not in text


def test_the_summary_of_an_empty_queue_has_no_dates(boss):
    summary = boss.get(SUMMARY).json()

    assert (summary["waiting"], summary["oldest_queued_at"], summary["expected_empty_at"], summary["going_next_24h"]) == (0, None, None, 0)


def test_bulk_send_and_manage_settings_holders_see_the_summary_and_everyone_else_gets_403(make_client, boss, dev_db):
    from wedding_api.seed_data import staff_id

    query(
        dev_db,
        "INSERT INTO grants (id, user_id, permission, scope, grantor_id, source) VALUES"
        f" (gen_random_uuid(), '{staff_id('inviter-3')}', 'bulk_send', NULL, '{staff_id('super-admin')}', 'direct')",
    )
    assert signed_in(make_client, "inviter-3").get(SUMMARY).status_code == 200
    assert boss.get(SUMMARY).status_code == 200
    for key in ("inviter-1", "coordinator-1"):
        refused = signed_in(make_client, key).get(SUMMARY)
        assert (refused.status_code, refused.json()) == (403, FORBIDDEN)


def test_a_manage_hot_periods_holder_sees_the_summary(make_client, boss, dev_db):
    from wedding_api import permissions

    if "manage_hot_periods" not in permissions.REGISTRY:
        pytest.skip("manage_hot_periods arrives with Hot Periods (#185)")
    from wedding_api.seed_data import staff_id

    query(
        dev_db,
        "INSERT INTO grants (id, user_id, permission, scope, grantor_id, source) VALUES"
        f" (gen_random_uuid(), '{staff_id('coordinator-1')}', 'manage_hot_periods', NULL, '{staff_id('super-admin')}', 'direct')",
    )
    assert signed_in(make_client, "coordinator-1").get(SUMMARY).status_code == 200


def test_the_nudge_runs_one_pass_at_once_for_the_same_callers(sending, dev_db, boss, make_client):
    queue(sending, 2)
    assert signed_in(make_client, "coordinator-1").post("/api/email-queue/run").status_code == 403

    ran = boss.post("/api/email-queue/run")

    assert ran.status_code == 200 and ran.json()["handed_over"] == 2
    assert statuses(dev_db) == [("test_message", "handed_over")] * 2
