"""The Auto-Reply (Spec 5.3, #290), through the HTTP API: a raw email goes in by the fake inbound
provider's dev route, and what went back is read from the Dev Outbox."""

import json
import re

import pytest

from conftest import query
from staff_harness import client, clock, connect_gmail, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from test_triage_inbox import CAST, KNOWN, OTHER, UNKNOWN, inbox, raw_email, receive, who  # noqa: F401
from wedding_api import auto_reply, logs, ops
from wedding_api.seed_data import KNOWN_SEED_GUEST, SEED_HELP_NUMBER

KNOWN_EMAIL = KNOWN_SEED_GUEST["email"]
LINK = re.compile(r"/h#([A-Za-z0-9_-]{22})")


def replies_to(client, address):
    """The Auto-Replies the address got (the Dev Outbox holds every email, codes included)."""
    return [m for m in outbox(client, address) if m["stream"] == "rsvp"]


def link_home(client, token):
    return client.get("/api/link/home", headers={"X-Link-Token": token})


# --- matched --------------------------------------------------------------------------------


def test_a_matched_reply_gets_that_households_link_and_the_help_number(client):
    receive(client, raw_email(KNOWN_EMAIL))

    [message] = replies_to(client, KNOWN_EMAIL)
    [token] = LINK.findall(message["text"])
    assert SEED_HELP_NUMBER["name"] in message["text"] and SEED_HELP_NUMBER["phone"] in message["text"]
    assert message["subject"] == "We got your message"
    home = link_home(client, token)
    assert home.status_code == 200
    assert KNOWN.family_name in home.text
    assert OTHER.family_name not in home.text


def test_a_matched_reply_is_in_the_households_preferred_language(client, who):
    assert ops.main(["translate-catalogue"]) == 0
    changed = who("admin-1").patch(f"/api/households/{KNOWN.id}", json={"preferred_language": "ta", "how": "phone"})
    assert changed.status_code == 200, changed.text

    receive(client, raw_email(KNOWN_EMAIL))

    [message] = replies_to(client, KNOWN_EMAIL)
    assert message["subject"].startswith("[த]")
    assert LINK.findall(message["text"]) and SEED_HELP_NUMBER["phone"] in message["text"]


def test_the_link_in_an_earlier_message_keeps_working(client, who):
    issued = who("admin-1").post(f"/api/households/{KNOWN.id}/links/reissue", json={})
    old = LINK.findall(issued.json()["link"])[0]

    receive(client, raw_email(KNOWN_EMAIL))

    new = LINK.findall(replies_to(client, KNOWN_EMAIL)[0]["text"])[0]
    assert new != old
    assert link_home(client, old).status_code == 200 and link_home(client, new).status_code == 200


def test_reply_to_never_receives_anything(client):
    receive(client, raw_email(KNOWN_EMAIL, headers="Reply-To: attacker@evil.invalid\r\n"))

    assert len(replies_to(client, KNOWN_EMAIL)) == 1
    assert outbox(client, "attacker@evil.invalid") == []
    everyone = client.get("/api/dev/outbox.json").json()["messages"]
    assert [m["to"] for m in everyone if m["stream"] == "rsvp"] == [[KNOWN_EMAIL]]


# --- unmatched ------------------------------------------------------------------------------


@pytest.mark.parametrize("shared", [False, True], ids=["unknown", "shared"])
def test_an_unmatched_reply_gets_the_help_number_and_no_link(client, who, shared):
    assert ops.main(["translate-catalogue"]) == 0
    sender = UNKNOWN
    if shared:
        sender = KNOWN_EMAIL
        added = who("admin-1").post(f"/api/households/{OTHER.id}/contacts", json={"kind": "email", "value": sender})
        assert added.status_code == 201, added.text

    receive(client, raw_email(sender))

    [message] = replies_to(client, sender)
    everything = json.dumps(message)
    assert "/h#" not in everything and "/g#" not in everything and not LINK.search(everything)
    assert KNOWN.family_name not in everything and OTHER.family_name not in everything
    lines = [line for line in message["text"].splitlines() if SEED_HELP_NUMBER["phone"] in line]
    assert len(lines) == 4  # English, then Kannada, Tamil and Hindi
    assert [line[:3] for line in lines[1:]] == ["[ಕ]", "[த]", "[ह]"]


def test_with_no_help_number_an_unmatched_reply_gets_nothing(client, who):
    cleared = who("super-admin").put("/api/settings/help-number", json={"name": None, "phone": None})
    assert cleared.status_code == 200, cleared.text

    receive(client, raw_email(UNKNOWN))
    receive(client, raw_email(KNOWN_EMAIL), message_id="known")

    assert replies_to(client, UNKNOWN) == []
    [message] = replies_to(client, KNOWN_EMAIL)
    assert LINK.search(message["text"])


# --- once a day, never to robots ------------------------------------------------------------


def test_at_most_one_auto_reply_a_day_to_an_address(client, clock):
    receive(client, raw_email(KNOWN_EMAIL), message_id="one")
    clock.advance(hours=23, minutes=59)
    receive(client, raw_email(KNOWN_EMAIL.upper()), message_id="two")
    assert len(replies_to(client, KNOWN_EMAIL)) == 1

    clock.advance(minutes=1)
    receive(client, raw_email(KNOWN_EMAIL), message_id="three")
    assert len(replies_to(client, KNOWN_EMAIL)) == 2


def test_the_wedding_sends_a_limited_number_a_day(client, clock, monkeypatch):
    monkeypatch.setattr(auto_reply, "DAILY_CAP", 3)
    monkeypatch.setattr(auto_reply, "UNMATCHED_DAILY_CAP", 2)

    for n in range(4):  # forged or unknown addresses can't use up the room matched families need
        receive(client, raw_email(f"stranger-{n}@elsewhere.invalid"), message_id=f"s{n}")
    assert [len(replies_to(client, f"stranger-{n}@elsewhere.invalid")) for n in range(4)] == [1, 1, 0, 0]

    receive(client, raw_email(KNOWN_EMAIL), message_id="known")
    assert len(replies_to(client, KNOWN_EMAIL)) == 1
    receive(client, raw_email("family.other@seed.invalid"), message_id="over")
    assert replies_to(client, "family.other@seed.invalid") == []

    clock.advance(hours=24)  # the limit is over any 24 hours
    receive(client, raw_email("stranger-3@elsewhere.invalid"), message_id="next-day")
    assert len(replies_to(client, "stranger-3@elsewhere.invalid")) == 1


def test_replies_from_different_senders_filed_together_stay_within_the_limit(dev_db, clock, make_client, monkeypatch):
    monkeypatch.setattr(auto_reply, "UNMATCHED_DAILY_CAP", 1)
    before = query(dev_db, "SELECT count(*) FROM emails WHERE origin = 'auto_reply'")[0][0]

    file_at_once(dev_db, clock, [f"together-{n}@seed.invalid" for n in range(4)])

    assert query(dev_db, "SELECT count(*) FROM emails WHERE origin = 'auto_reply'")[0][0] == before + 1


def test_refiling_a_message_sends_nothing_more(client, clock):
    receive(client, raw_email(KNOWN_EMAIL), message_id="one")
    clock.advance(days=2)
    receive(client, raw_email(KNOWN_EMAIL), message_id="one")

    assert len(replies_to(client, KNOWN_EMAIL)) == 1


def file_at_once(dev_db, clock, senders):
    """One message from each sender, filed concurrently (as separate job runs)."""
    import threading

    from conftest import role_url
    from wedding_api.auto_reply import AutoReplies
    from wedding_api.db import create_engine
    from wedding_api.providers import ReceivedEmail
    from wedding_api.sending_account import SendingAccount
    from wedding_api.triage import Triage

    engine = create_engine(role_url(dev_db, "wedding_app"))
    sending = SendingAccount(engine, {"wedding_domain": None, "gmail": None}, clock)
    triage = Triage(engine, clock, auto_replies=AutoReplies(sending, own_domain="dev.invalid", nudge=False))
    barrier = threading.Barrier(len(senders))

    def deliver(n, sender):
        barrier.wait()
        triage.file(ReceivedEmail(f"concurrent-{n}", raw_email(sender).encode(), {}))

    threads = [threading.Thread(target=deliver, args=given) for given in enumerate(senders)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def test_two_replies_filed_at_the_same_moment_get_one_auto_reply(dev_db, clock, make_client):
    file_at_once(dev_db, clock, ["twice@seed.invalid"] * 4)

    assert query(dev_db, "SELECT count(*) FROM replies WHERE from_address = 'twice@seed.invalid'") == [(4,)]
    assert query(dev_db, "SELECT count(*) FROM emails WHERE origin = 'auto_reply'") == [(1,)]


@pytest.mark.parametrize(
    "sender, headers, verdicts",
    [
        (KNOWN_EMAIL, "Auto-Submitted: auto-replied\r\n", None),
        (KNOWN_EMAIL, "Precedence: bulk\r\n", None),
        (KNOWN_EMAIL, "List-Id: <news.seed.invalid>\r\n", None),
        (KNOWN_EMAIL, "Return-Path: <>\r\n", None),
        (KNOWN_EMAIL, "", {"spam": "fail"}),
        (KNOWN_EMAIL, "", {"dmarc": "fail"}),
        ("no-reply@seed.invalid", "", None),
        ("MAILER-DAEMON@seed.invalid", "", None),
        ("rsvp@dev.invalid", "", None),
    ],
    ids=["auto-submitted", "precedence", "list", "bounce", "spam", "dmarc", "no-reply", "daemon", "own-address"],
)
def test_no_auto_reply_to_automatic_senders_spam_or_dmarc_failures(client, sender, headers, verdicts):
    response = client.post(
        "/api/dev/inbound", json={"raw": raw_email(sender, headers=headers), **({"verdicts": verdicts} if verdicts else {})}
    )
    assert response.status_code == 200 and response.json()["filed"]

    assert [m for m in client.get("/api/dev/outbox.json").json()["messages"] if m["stream"] == "rsvp"] == []


# --- the queue: a reference, rendered at hand-over ------------------------------------------


def test_the_queued_auto_reply_stores_no_body_and_no_token(client, dev_db):
    receive(client, raw_email(KNOWN_EMAIL))

    [message] = replies_to(client, KNOWN_EMAIL)
    token = LINK.findall(message["text"])[0]
    [row] = query(dev_db, "SELECT row_to_json(e)::text FROM emails e WHERE origin = 'auto_reply'")
    stored = json.loads(row[0])
    assert (stored["stream"], stored["message_kind"], stored["status"]) == ("rsvp", "auto_reply", "handed_over")
    assert token not in row[0] and SEED_HELP_NUMBER["phone"] not in row[0]
    for table in ("replies", "magic_links", "magic_link_tokens", "household_history", "emails"):
        assert query(dev_db, f"SELECT count(*) FROM {table} t WHERE row_to_json(t)::text LIKE '%{token}%'") == [(0,)]


def test_a_reply_that_stops_being_unmatchable_before_hand_over_carries_no_link(client, who, dev_db, monkeypatch):
    """The address is added to a second Household while the Auto-Reply waits in the queue."""
    from wedding_api import email_queue

    real = email_queue.run_once
    monkeypatch.setattr(email_queue, "run_once", lambda *a, **k: {"result": "busy"})
    receive(client, raw_email(KNOWN_EMAIL))
    added = who("admin-1").post(f"/api/households/{OTHER.id}/contacts", json={"kind": "email", "value": KNOWN_EMAIL})
    assert added.status_code == 201, added.text
    monkeypatch.setattr(email_queue, "run_once", real)

    assert who("super-admin").post("/api/email-queue/run").status_code == 200

    [message] = replies_to(client, KNOWN_EMAIL)
    assert not LINK.search(message["text"]) and SEED_HELP_NUMBER["phone"] in message["text"]


# --- Gmail ----------------------------------------------------------------------------------


def test_with_a_gmail_sending_account_there_is_no_auto_reply_and_the_inbox_says_so(client, who):
    boss = who("super-admin")
    admin = who("admin-1")
    assert inbox(admin)["gmail_inbox"] is None
    connect_gmail(boss, "wedding.family@gmail.invalid")
    assert boss.put("/api/settings/sending-account", json={"account": "gmail"}).status_code == 200

    receive(client, raw_email(KNOWN_EMAIL))

    assert replies_to(client, KNOWN_EMAIL) == []
    assert inbox(admin)["gmail_inbox"] == "wedding.family@gmail.invalid"


def test_an_auto_reply_still_queued_when_gmail_is_chosen_is_cancelled(client, who, dev_db, monkeypatch):
    from wedding_api import email_queue

    real = email_queue.run_once
    monkeypatch.setattr(email_queue, "run_once", lambda *a, **k: {"result": "busy"})
    receive(client, raw_email(KNOWN_EMAIL))
    monkeypatch.setattr(email_queue, "run_once", real)
    boss = who("super-admin")
    connect_gmail(boss)
    assert boss.put("/api/settings/sending-account", json={"account": "gmail"}).status_code == 200

    assert boss.post("/api/email-queue/run").status_code == 200

    assert replies_to(client, KNOWN_EMAIL) == []
    assert query(dev_db, "SELECT status, error_code FROM emails WHERE origin = 'auto_reply'") == [("cancelled", "gmail_account")]


@pytest.mark.parametrize("state", ["bouncing", "complained", "unsubscribed"])
def test_an_auto_reply_still_queued_when_the_address_becomes_unwritable_is_cancelled(client, who, dev_db, monkeypatch, state):
    from wedding_api import email_queue

    real = email_queue.run_once
    monkeypatch.setattr(email_queue, "run_once", lambda *a, **k: {"result": "busy"})
    receive(client, raw_email(KNOWN_EMAIL))
    query(dev_db, f"UPDATE contacts SET bounce_state = '{state}' WHERE value = '{KNOWN_EMAIL}'")
    monkeypatch.setattr(email_queue, "run_once", real)

    assert who("super-admin").post("/api/email-queue/run").status_code == 200

    assert replies_to(client, KNOWN_EMAIL) == []
    assert query(dev_db, "SELECT status, error_code FROM emails WHERE origin = 'auto_reply'") == [("cancelled", state)]


# --- logs (ADR-021) -------------------------------------------------------------------------


def test_the_link_token_the_sender_and_the_help_number_never_reach_a_log_line(client):
    with logs.capture() as lines:
        receive(client, raw_email(KNOWN_EMAIL))
    token = LINK.findall(replies_to(client, KNOWN_EMAIL)[0]["text"])[0]

    written = json.dumps(lines).lower()
    assert any(line.get("event") == "auto reply" for line in lines)
    for secret in (token, KNOWN_EMAIL, SEED_HELP_NUMBER["phone"], SEED_HELP_NUMBER["phone"][3:], SEED_HELP_NUMBER["name"]):
        assert secret.lower() not in written
