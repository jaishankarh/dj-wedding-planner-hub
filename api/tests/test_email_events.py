"""SES delivery, bounce and complaint status (Spec 4.5, #192): the ops function's job entry point is
called with the events EventBridge sends (the envelope with SES's event record as `detail`, in the
shapes AWS documents for event publishing), and what staff see is read over the HTTP API. Real
PostgreSQL, seed wedding, fake senders (their message ids stand in for SES's)."""

import json
import uuid

import pytest
import sqlalchemy as sa

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from test_bulk_runs import BASE, add_second_email, emails_of, pick, preview, send, signed_in
from wedding_api import logs, ops, ops_lambda
from wedding_api.providers.aws import SesEmailSender
from wedding_api.seed_data import seed_email, staff_id
from wedding_api.sending_account import PlainMessage, SendingAccount

AT = "2027-01-04T09:05:00.000Z"
DIAGNOSTIC = "smtp; 550 5.1.1 user unknown"
DETAIL_TYPES = {
    "Delivery": "Email Delivered", "Bounce": "Email Bounced", "Complaint": "Email Complaint Received",
    "Reject": "Email Rejected", "DeliveryDelay": "Email Delivery Delayed",
}


def record(kind, message_id, address, *, bounce="Permanent", feedback=None):
    """SES's event record of one kind (`detail` of the EventBridge event)."""
    mail = {
        "timestamp": AT, "messageId": message_id, "source": "invites@seed.invalid", "destination": [address],
        "tags": {"ses:configuration-set": ["wedding-staging-ses"], "stream": ["invites"]},
    }
    body = {
        "Delivery": ("delivery", {"timestamp": AT, "recipients": [address], "processingTimeMillis": 546,
                                  "smtpResponse": "250 2.0.0 OK", "reportingMTA": "a8-70.smtp-out.amazonses.com"}),
        "Bounce": ("bounce", {"bounceType": bounce, "bounceSubType": "General", "timestamp": AT, "feedbackId": "fb-1",
                              "bouncedRecipients": [{"emailAddress": address, "action": "failed", "status": "5.1.1",
                                                     "diagnosticCode": DIAGNOSTIC}]}),
        "Complaint": ("complaint", {"complainedRecipients": [{"emailAddress": address}], "timestamp": AT, "feedbackId": "fb-2",
                                    **({"complaintFeedbackType": feedback} if feedback else {})}),
        "Reject": ("reject", {"reason": "Bad content"}),
        "DeliveryDelay": ("deliveryDelay", {"timestamp": AT, "delayType": "TransientCommunicationFailure",
                                            "delayedRecipients": [{"emailAddress": address, "status": "4.4.1",
                                                                   "diagnosticCode": DIAGNOSTIC}]}),
    }[kind]
    return {"eventType": kind, "mail": mail, body[0]: body[1]}


def event(kind, message_id, address, *, event_id=None, **extra):
    return {
        "version": "0", "id": event_id or str(uuid.uuid4()), "detail-type": DETAIL_TYPES[kind], "source": "aws.ses",
        "account": "111122223333", "time": AT, "region": "ap-south-1",
        "resources": ["arn:aws:ses:ap-south-1:111122223333:configuration-set/wedding-staging-ses"],
        "detail": record(kind, message_id, address, **extra),
    }


def deliver(kind, sent, **extra):
    return ops_lambda.handler(event(kind, sent["message_id"], sent["address"], **extra))


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def sent_emails(dev_db, run):
    rows = query(
        dev_db,
        "SELECT e.id, e.provider_message_id, e.recipient, d.household_id, d.id FROM emails e"
        f" JOIN invitation_dispatches d ON d.email_id = e.id WHERE d.bulk_run_id = '{run['id']}' ORDER BY e.seq",
    )
    return [{"email": str(r[0]), "message_id": r[1], "address": r[2], "household": str(r[3]), "dispatch": str(r[4])} for r in rows]


def run_sent(boss, dev_db, **filters):
    _, run = send(boss, **filters)
    while query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0]:
        assert ops.main(["send-queue"]) == 0
    return run, sent_emails(dev_db, run)


def status_of(boss, run, sent):
    detail = boss.get(f"{BASE}/{run['id']}").json()
    household = next(h for h in detail["households"] if h["household_id"] == sent["household"])
    return next(e for e in household["emails"] if e["address"] == sent["address"])


def stored(dev_db, sent):
    return query(dev_db, f"SELECT status FROM emails WHERE id = '{sent['email']}'")[0][0]


def contact_of(boss, sent):
    household = boss.get(f"/api/households/{sent['household']}").json()
    return next(c for c in household["contacts"] if c["value"] == sent["address"])


def invitation_status(boss, household_id):
    return boss.get(f"/api/households/{household_id}/dispatches").json()["invitation_status"]["status"]


# --- each event -----------------------------------------------------------------------------


def test_a_delivery_moves_the_email_and_the_dispatch_to_delivered(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    report = deliver("Delivery", sent[0])

    assert report["result"] == "recorded"
    assert status_of(boss, run, sent[0])["status"] == "delivered"
    assert stored(dev_db, sent[0]) == "delivered"
    assert boss.get(f"{BASE}/{run['id']}").json()["counts"]["delivered"] == 1
    assert contact_of(boss, sent[0])["bounce_state"] == "none"


def test_a_permanent_bounce_marks_the_contact_bouncing_and_the_household_for_a_personal_send(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    one = next(s for s in sent if sum(o["household"] == s["household"] for o in sent) == 1)

    deliver("Bounce", one)

    row = status_of(boss, run, one)
    assert (row["status"], row["bounce_state"]) == ("bounced", "bouncing")
    assert stored(dev_db, one) == "bounced"
    assert contact_of(boss, one)["bounce_state"] == "bouncing"
    assert invitation_status(boss, one["household"]) == "bounced"
    listed = next(h for h in boss.get("/api/households?limit=200").json()["households"] if h["id"] == one["household"])
    assert listed["bouncing_email"] is True
    again = preview(boss, send_again=True)
    assert (one["address"], "bouncing") in {(b["address"], b["state"]) for b in again["bouncing"]}


def test_correcting_the_address_clears_the_bouncing_mark(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    one = sent[0]
    deliver("Bounce", one)
    contact = contact_of(boss, one)

    fixed = boss.patch(f"/api/households/{one['household']}/contacts/{contact['id']}", json={"value": "fixed.address@seed.invalid"})

    assert fixed.status_code == 200, fixed.text
    new = next(c for c in fixed.json()["contacts"] if c["value"] == "fixed.address@seed.invalid")
    assert new["bounce_state"] == "none"
    again = preview(boss, send_again=True)
    row = next(r for r in again["recipients"] if r["household_id"] == one["household"])
    assert "fixed.address@seed.invalid" in row["addresses"]
    assert one["address"] not in {b["address"] for b in again["bouncing"]}


def test_a_transient_bounce_only_records_the_event(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    report = deliver("Bounce", sent[0], bounce="Transient")

    assert report["result"] == "recorded"
    assert status_of(boss, run, sent[0])["status"] == "handed_over" and stored(dev_db, sent[0]) == "handed_over"
    assert contact_of(boss, sent[0])["bounce_state"] == "none"
    events = query(dev_db, f"SELECT status, detail_code FROM dispatch_status_events WHERE dispatch_id = '{sent[0]['dispatch']}' ORDER BY seq")
    assert [tuple(e) for e in events][-1] == ("bounced", "bounce_transient")


def test_a_delay_only_records_the_event(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    deliver("DeliveryDelay", sent[0])

    assert status_of(boss, run, sent[0])["status"] == "handed_over" and stored(dev_db, sent[0]) == "handed_over"
    history = query(dev_db, f"SELECT status_history FROM emails WHERE id = '{sent[0]['email']}'")[0][0]
    assert history[-1]["detail"] == "delayed"


def test_a_complaint_marks_the_contact_and_stops_bulk_email_to_it(boss, client, dev_db):
    run, sent = run_sent(boss, dev_db)

    deliver("Complaint", sent[0], feedback="abuse")

    assert status_of(boss, run, sent[0])["status"] == "complained"
    assert contact_of(boss, sent[0])["bounce_state"] == "complained"
    before = len(outbox(client, sent[0]["address"]))
    again = preview(boss, send_again=True)
    assert (sent[0]["address"], "complained") in {(b["address"], b["state"]) for b in again["bouncing"]}
    assert boss.post(BASE, json={"preview_token": again["preview_token"], "keep_ready": False}).status_code == 201
    while query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0]:
        assert ops.main(["send-queue"]) == 0
    assert len(outbox(client, sent[0]["address"])) == before


def test_a_not_spam_report_changes_nothing(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    deliver("Complaint", sent[0], feedback="not-spam")

    assert status_of(boss, run, sent[0])["status"] == "handed_over"
    assert contact_of(boss, sent[0])["bounce_state"] == "none"


def test_a_reject_is_failed_and_raises_the_failed_send_event(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    lines = []

    with logs.watch(lines.append):
        deliver("Reject", sent[0])

    assert status_of(boss, run, sent[0])["status"] == "failed" and stored(dev_db, sent[0]) == "failed"
    assert contact_of(boss, sent[0])["bounce_state"] == "none"
    (failed,) = [line for line in lines if line["event"] == "email send failed"]
    assert failed["error_code"] == "rejected"


def test_an_unknown_message_id_is_counted_and_dropped(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    before = query(dev_db, "SELECT count(*) FROM dispatch_status_events")[0][0]
    lines = []

    with logs.watch(lines.append):
        report = ops_lambda.handler(event("Bounce", "0100018f-unknown", sent[0]["address"]))

    assert report["result"] == "unknown"
    assert query(dev_db, "SELECT count(*) FROM dispatch_status_events")[0][0] == before
    assert contact_of(boss, sent[0])["bounce_state"] == "none"
    assert any(line["event"] == "email event" and line.get("result") == "unknown" and line.get("count") == 1 for line in lines)


@pytest.mark.parametrize(
    "kinds, final",
    [
        (["Bounce", "Delivery"], "bounced"),
        (["Delivery", "Bounce"], "bounced"),
        (["Delivery", "Complaint"], "complained"),
        (["Complaint", "Delivery"], "complained"),
        (["Delivery", "DeliveryDelay"], "delivered"),
        (["Complaint", "Bounce"], "complained"),
    ],
)
def test_events_out_of_order_only_move_a_status_forward(boss, dev_db, kinds, final):
    run, sent = run_sent(boss, dev_db)

    for kind in kinds:
        deliver(kind, sent[0])

    assert status_of(boss, run, sent[0])["status"] == final and stored(dev_db, sent[0]) == final
    if "Complaint" in kinds:
        assert contact_of(boss, sent[0])["bounce_state"] == "complained"


def test_the_same_event_delivered_twice_is_recorded_once(boss, dev_db):
    run, sent = run_sent(boss, dev_db)

    first = deliver("Delivery", sent[0], event_id="same-event")
    second = deliver("Delivery", sent[0], event_id="same-event")

    assert (first["result"], second["result"]) == ("recorded", "duplicate")
    history = query(dev_db, f"SELECT status_history FROM emails WHERE id = '{sent[0]['email']}'")[0][0]
    assert [h["status"] for h in history].count("delivered") == 1


def test_an_event_of_another_kind_or_a_broken_one_is_ignored(dev_db):
    send_event = {**event("Delivery", "m", "a@seed.invalid"), "detail": {"eventType": "Send", "mail": {"messageId": "m"}}}

    assert ops_lambda.handler(send_event)["result"] == "ignored"
    assert ops_lambda.handler({"source": "aws.ses", "detail": "nonsense"})["result"] == "ignored"


def test_a_sign_in_code_gets_the_same_recording(boss, dev_db):
    email_id, message_id = query(dev_db, "SELECT id, provider_message_id FROM emails WHERE stream = 'codes' ORDER BY seq DESC LIMIT 1")[0]

    deliver("Delivery", {"message_id": message_id, "address": seed_email("super-admin")})

    assert query(dev_db, f"SELECT status FROM emails WHERE id = '{email_id}'")[0][0] == "delivered"


def test_a_household_with_one_bounced_and_one_delivered_address_counts_as_delivered(boss, dev_db):
    household = pick(preview(boss))[0]
    add_second_email(boss, household)
    run, sent = run_sent(boss, dev_db)
    first, second = [s for s in sent if s["household"] == str(household.id)]

    deliver("Delivery", first)
    deliver("Bounce", second)

    assert invitation_status(boss, str(household.id)) == "delivered"
    listed = next(h for h in boss.get("/api/households?limit=200").json()["households"] if h["id"] == str(household.id))
    assert listed["bouncing_email"] is True


def test_no_log_line_carries_an_address_or_sess_diagnostic_text(boss, dev_db):
    run, sent = run_sent(boss, dev_db)
    lines = []

    with logs.watch(lines.append):
        for kind in ("Delivery", "Bounce", "Complaint", "Reject", "DeliveryDelay"):
            deliver(kind, sent[0])

    written = json.dumps(lines)
    assert lines and sent[0]["address"] not in written and DIAGNOSTIC not in written and "Bad content" not in written


# --- who sees it ------------------------------------------------------------------------------


def test_status_and_badges_stay_inside_the_callers_reach(boss, make_client, dev_db):
    run, sent = run_sent(boss, dev_db)
    mine = {str(r[0]) for r in query(dev_db, f"SELECT id FROM households WHERE proposer_id = '{staff_id('inviter-3')}'")}
    theirs = next(s for s in sent if s["household"] not in mine)
    own = next(s for s in sent if s["household"] in mine)
    for one in (theirs, own):
        deliver("Bounce", one)
    made = boss.post(f"/api/access/people/{staff_id('inviter-3')}/grants", json={"permission": "bulk_send"})
    assert made.status_code in (200, 201), made.text
    inviter = signed_in(make_client, "inviter-3")

    circle = inviter.get("/api/circle?limit=200").json()["households"]
    view = inviter.get(f"/api/circle/{own['household']}").json()

    assert next(h for h in circle if h["id"] == own["household"])["bouncing_email"] is True
    assert next(c for c in view["contacts"] if c["value"] == own["address"])["bounce_state"] == "bouncing"
    assert theirs["household"] not in {h["id"] for h in circle}
    assert inviter.get(f"/api/circle/{theirs['household']}").status_code == 404
    assert inviter.get(f"/api/households/{theirs['household']}/dispatches").status_code in (403, 404)
    listed = inviter.get(f"{BASE}/{run['id']}").json()
    assert theirs["household"] not in {h["household_id"] for h in listed["households"]}
    assert theirs["address"] not in json.dumps([circle, listed])


def test_the_seed_shows_a_bounced_invitation_and_its_bouncing_address(boss):
    runs = boss.get(BASE).json()["runs"]
    bounced = [
        e for run in runs for h in boss.get(f"{BASE}/{run['id']}").json()["households"] for e in h["emails"] if e["status"] == "bounced"
    ]

    assert [e["bounce_state"] for e in bounced] == ["bouncing"]


def test_a_send_with_no_sender_raises_the_failed_send_event(dev_db):
    engine = sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1))
    lines = []
    sending = SendingAccount(engine, {"wedding_domain": None})

    with logs.watch(lines.append):
        record_ = sending.submit("codes", "someone@seed.invalid", PlainMessage("s", "t"), "code", "test")

    engine.dispose()
    assert record_.status == "failed"
    assert [line["error_code"] for line in lines if line["event"] == "email send failed"] == ["account_not_ready"]


def test_ses_sends_name_the_environments_configuration_set_so_its_events_are_published():
    sent = []

    class Ses:
        def send_email(self, **kwargs):
            sent.append(kwargs)
            return {"MessageId": "m-1"}

    SesEmailSender(Ses(), "wedding.test", "wedding-staging-ses").send("invites", "a@seed.invalid", "s", "t")
    SesEmailSender(Ses(), "wedding.test").send("invites", "a@seed.invalid", "s", "t")

    assert sent[0]["ConfigurationSetName"] == "wedding-staging-ses"
    assert "ConfigurationSetName" not in sent[1]
