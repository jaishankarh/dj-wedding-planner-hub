"""Unsubscribe and suppression come from SES (ADR-029, 2026-12-23): Bulk Invitation email, and only it,
goes with SES list management; SES's Subscription events and its bounce of an unsubscribed recipient mark
the address, so staff see it and Bulk leaves it out. Real PostgreSQL, seed wedding, fake senders."""

import json
import uuid

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from test_bulk_runs import BASE, preview, send, signed_in
from test_email_events import AT, contact_of, deliver, run_sent, status_of, stored
from wedding_api import logs, ops, ops_lambda
from wedding_api.providers.aws import SesEmailSender
from wedding_api.providers.registry import ProviderConfigError, build_email_senders
from wedding_api.providers.staging_guard import AllowListEmailSender
from wedding_api.seed_data import seed_email
from wedding_api.settings import load_settings

LINE = "To stop these emails: {unsubscribe_url}"
TOPIC = "invitations"
LATER = "2027-01-04T10:00:00.000Z"


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


@pytest.fixture(autouse=True)
def topic(app_env, monkeypatch):
    monkeypatch.setenv("SES_CONTACT_LIST", "wedding")
    monkeypatch.setenv("SES_CONTACT_TOPIC", TOPIC)


# --- what SES is asked to send ---------------------------------------------------------------


class Ses:
    def __init__(self):
        self.sent = []

    def send_email(self, **kwargs):
        self.sent.append(kwargs)
        return {"MessageId": f"m-{len(self.sent)}"}


def test_an_unsubscribable_email_carries_the_contact_list_topic_and_ses_unsubscribe_address():
    ses = Ses()

    SesEmailSender(ses, "wedding.test", contact_list=("wedding", TOPIC)).send(
        "invites", "a@seed.invalid", "s", "Hello", "<p>Hello</p>", unsubscribe_line=LINE
    )

    (call,) = ses.sent
    assert call["ListManagementOptions"] == {"ContactListName": "wedding", "TopicName": TOPIC}
    body = call["Content"]["Simple"]["Body"]
    assert body["Text"]["Data"] == "Hello\n\nTo stop these emails: {{amazonSESUnsubscribeUrl}}"
    assert body["Html"]["Data"] == '<p>Hello</p><p>To stop these emails: <a href="{{amazonSESUnsubscribeUrl}}">{{amazonSESUnsubscribeUrl}}</a></p>'


def test_other_email_and_a_sender_without_a_contact_list_carry_none_of_it():
    ses = Ses()

    SesEmailSender(ses, "wedding.test", contact_list=("wedding", TOPIC)).send("codes", "a@seed.invalid", "s", "123456")
    SesEmailSender(ses, "wedding.test").send("invites", "a@seed.invalid", "s", "Hello", unsubscribe_line=LINE)

    for call, text in zip(ses.sent, ("123456", "Hello")):
        assert "ListManagementOptions" not in call
        assert call["Content"]["Simple"]["Body"]["Text"]["Data"] == text


def test_stagings_guard_passes_the_unsubscribe_line_through():
    ses = Ses()

    AllowListEmailSender(SesEmailSender(ses, "wedding.test", contact_list=("wedding", "staging-test")), ["a@seed.invalid"]).send(
        "invites", "a@seed.invalid", "s", "Hello", unsubscribe_line=LINE
    )

    assert ses.sent[0]["ListManagementOptions"]["TopicName"] == "staging-test"


def aws_settings(**extra):
    return load_settings(
        {"APP_ENV": "production", "EMAIL_PROVIDER": "aws", "EMAIL_FROM_DOMAIN": "wedding.test", **extra},
        ssm_client=_NoParameters(),
    )


class _NoParameters:
    def get_paginator(self, _):
        class Pages:
            def paginate(self, **_):
                return [{"Parameters": []}]

        return Pages()


@pytest.mark.parametrize("name, other", [("SES_CONTACT_LIST", "SES_CONTACT_TOPIC"), ("SES_CONTACT_TOPIC", "SES_CONTACT_LIST")])
def test_half_a_contact_list_setting_refuses_startup(monkeypatch, name, other):
    monkeypatch.delenv(other, raising=False)

    with pytest.raises(ProviderConfigError, match=other):
        build_email_senders(aws_settings(**{name: "wedding"}))


# --- which emails ask for it -----------------------------------------------------------------


def test_only_bulk_invitation_email_is_unsubscribable(boss, client, dev_db):
    run, sent = run_sent(boss, dev_db)

    invitation = outbox(client, sent[0]["address"])[-1]
    code = outbox(client, seed_email("super-admin"))[-1]

    assert "{unsubscribe_url}" in invitation["unsubscribe_line"]
    assert "{unsubscribe_url}" not in invitation["text"]
    assert code["stream"] == "codes" and code["unsubscribe_line"] is None


def test_a_welcome_email_is_not_unsubscribable(boss, client, dev_db):
    made = boss.post("/api/people", json={"name": "New Person", "email": "new.person@seed.invalid", "role": "coordinator"})
    assert made.status_code == 201, made.text

    (welcome,) = outbox(client, "new.person@seed.invalid")

    assert welcome["unsubscribe_line"] is None


# --- what SES tells us -----------------------------------------------------------------------


def subscription(sent, *, status="OptOut", topic=TOPIC, everything=False, at=AT, event_id=None):
    return {
        "version": "0", "id": event_id or str(uuid.uuid4()), "detail-type": "Email Subscription", "source": "aws.ses",
        "account": "111122223333", "time": at, "region": "ap-south-1",
        "detail": {
            "eventType": "Subscription",
            "mail": {"messageId": sent["message_id"], "destination": [sent["address"]]},
            "subscription": {
                "contactList": "wedding", "timestamp": at, "source": "UnsubscribeHeader",
                "newTopicPreferences": {
                    "unsubscribeAll": everything,
                    "topicSubscriptionStatus": [{"topicName": topic, "subscriptionStatus": status}],
                },
                "oldTopicPreferences": {"unsubscribeAll": False, "topicSubscriptionStatus": []},
            },
        },
    }


@pytest.mark.parametrize("change", [{}, {"status": "OptIn", "everything": True}])
def test_an_unsubscribe_marks_the_contact_and_bulk_leaves_it_out(boss, client, dev_db, change):
    run, sent = run_sent(boss, dev_db)
    one = sent[0]

    report = ops_lambda.handler(subscription(one, **change))

    assert report["result"] == "recorded"
    assert contact_of(boss, one)["bounce_state"] == "unsubscribed"
    assert status_of(boss, run, one)["bounce_state"] == "unsubscribed"
    assert status_of(boss, run, one)["status"] == stored(dev_db, one) == "handed_over"  # the email itself did go
    before = len(outbox(client, one["address"]))
    again = preview(boss, send_again=True)
    assert (one["address"], "unsubscribed") in {(b["address"], b["state"]) for b in again["bouncing"]}
    assert boss.post(BASE, json={"preview_token": again["preview_token"], "keep_ready": False}).status_code == 201
    while query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0]:
        assert ops.main(["send-queue"]) == 0
    assert len(outbox(client, one["address"])) == before


def test_unsubscribing_from_another_topic_changes_nothing(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    ops_lambda.handler(subscription(sent[0], topic="staging-test"))

    assert contact_of(boss, sent[0])["bounce_state"] == "none"


def test_subscribing_again_clears_the_mark_and_a_late_older_event_does_not_bring_it_back(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    one = sent[0]

    ops_lambda.handler(subscription(one))
    ops_lambda.handler(subscription(one, status="OptIn", at=LATER))
    assert contact_of(boss, one)["bounce_state"] == "none"

    ops_lambda.handler(subscription(one))
    assert contact_of(boss, one)["bounce_state"] == "none"


def test_a_newer_resubscribe_that_arrives_before_an_older_unsubscribe_wins(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    one = sent[0]

    ops_lambda.handler(subscription(one, status="OptIn", at=LATER))
    ops_lambda.handler(subscription(one))

    assert contact_of(boss, one)["bounce_state"] == "none"


@pytest.mark.parametrize("kind, state", [("Bounce", "bouncing"), ("Complaint", "complained")])
def test_subscribing_again_never_clears_a_bounce_or_a_complaint(boss, dev_db, kind, state):
    run, sent = run_sent(boss, dev_db)

    deliver(kind, sent[0])
    ops_lambda.handler(subscription(sent[0], status="OptIn", at=LATER))

    assert contact_of(boss, sent[0])["bounce_state"] == state


def test_an_unsubscribe_never_overwrites_a_complaint(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    deliver("Complaint", sent[0])
    ops_lambda.handler(subscription(sent[0], at=LATER))

    assert contact_of(boss, sent[0])["bounce_state"] == "complained"


def test_ses_refusing_an_unsubscribed_recipient_marks_it_unsubscribed_not_bouncing(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    one = sent[0]
    bounce = {
        "version": "0", "id": str(uuid.uuid4()), "source": "aws.ses", "time": AT,
        "detail": {
            "eventType": "Bounce", "mail": {"messageId": one["message_id"]},
            "bounce": {"bounceType": "Permanent", "bounceSubType": "UnsubscribedRecipient", "timestamp": AT},
        },
    }

    ops_lambda.handler(bounce)

    assert status_of(boss, run, one)["status"] == "bounced"
    assert contact_of(boss, one)["bounce_state"] == "unsubscribed"


def test_a_repeated_or_unknown_or_broken_subscription_event(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    first = ops_lambda.handler(subscription(sent[0], event_id="same"))
    second = ops_lambda.handler(subscription(sent[0], event_id="same"))
    unknown = ops_lambda.handler(subscription({**sent[0], "message_id": "0100018f-unknown"}))
    broken = subscription(sent[0])
    broken["detail"]["subscription"] = {"timestamp": AT}

    assert (first["result"], second["result"], unknown["result"]) == ("recorded", "duplicate", "unknown")
    assert ops_lambda.handler(broken)["result"] == "ignored"


def test_a_subscription_event_logs_no_address(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    lines = []

    with logs.watch(lines.append):
        ops_lambda.handler(subscription(sent[0]))

    assert lines and sent[0]["address"] not in json.dumps(lines)
