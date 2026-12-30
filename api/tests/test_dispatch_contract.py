"""The Dispatch module's contract (Spec 4.4, #214): this test plays Spec 4.5's part, writing a Bulk
Dispatch and then SES-like events, duplicated and out of order, through `record` and
`record_status` only. Against a real PostgreSQL with the seed wedding."""

import uuid
from datetime import timedelta

import pytest
import sqlalchemy as sa

from staff_harness import clock, dev_db  # noqa: F401 (fixtures)
from conftest import roles_env
from wedding_api.access import Reach
from wedding_api.db import create_engine
from wedding_api.dispatch import Dispatches, Refused
from wedding_api.households import Households, NotFound
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import build_cast, household_contacts, staff_id

CAST = build_cast()
HOUSEHOLD, OTHER = [  # with an email Contact, never sent in the seed
    h for h in CAST.households[10:] if any(c.kind == "email" for c in household_contacts(CAST)[h.key])
][:2]
SENDER = staff_id("admin-1")


@pytest.fixture
def engine(dev_db):
    made = create_engine(roles_env(dev_db)["database_url"])
    yield made
    made.dispose()


@pytest.fixture
def log(engine, clock):
    return Dispatches(engine, clock)


def email_of(engine, clock, household) -> uuid.UUID:
    found = Households(engine, clock).get(household.id)
    return uuid.UUID(next(c for c in found["contacts"] if c["kind"] == "email")["id"])


def bulk(log, contact, **changes):
    values = dict(
        household_id=HOUSEHOLD.id, channel="email", mode="bulk", sender_id=SENDER, contact_id=contact,
        ceremonies=[ceremony_id("reception")], assets=[], language="en", message_version="0123456789ab",
        client_id=uuid.uuid4(), sending_account="wedding_domain", email_stream="invitations", provider="ses",
        status="queued",
    )
    values.update(changes)
    return log.record(**values)


def status(log, household=HOUSEHOLD):
    return log.invitation_status(household.id)


def events(log, dispatch_id):
    found = next(d for d in log.history(HOUSEHOLD.id) if d["id"] == str(dispatch_id))
    return found["status"], [e["status"] for e in found["events"]]


def test_a_bulk_dispatch_moves_forward_and_duplicates_and_late_events_never_move_it_back(log, engine, clock):
    assert status(log) == {"status": "not_sent", "mode": None}
    made = bulk(log, email_of(engine, clock, HOUSEHOLD))
    assert made.created
    assert status(log) == {"status": "queued", "mode": "bulk"}

    at = clock()
    assert log.record_status(made.id, "handed_over", at=at, source="provider", provider="ses", provider_message_id="m-1")
    assert status(log) == {"status": "sent", "mode": "bulk"}
    assert log.record_status(made.id, "bounced", at=at + timedelta(minutes=2), source="provider", provider_event_id="ev-bounce", detail_code="permanent")
    # the same event again, then a Delivery that happened before the bounce but arrives after it
    assert not log.record_status(made.id, "bounced", at=at + timedelta(minutes=2), source="provider", provider_event_id="ev-bounce")
    assert log.record_status(made.id, "delivered", at=at + timedelta(minutes=1), source="provider", provider_event_id="ev-delivery")

    assert events(log, made.id) == ("bounced", ["queued", "handed_over", "bounced", "delivered"])
    assert status(log) == {"status": "bounced", "mode": "bulk"}

    # a later send replaces the earlier Bounced
    clock.advance(minutes=5)
    again = bulk(log, email_of(engine, clock, HOUSEHOLD))
    log.record_status(again.id, "delivered", at=clock(), source="provider", provider_event_id="ev-2")
    assert status(log) == {"status": "delivered", "mode": "bulk"}


def test_a_transient_event_can_be_kept_without_moving_the_status(log, engine, clock):
    made = bulk(log, email_of(engine, clock, HOUSEHOLD), status="handed_over")

    log.record_status(made.id, "bounced", at=clock(), source="provider", provider_event_id="soft", moves=False)

    assert events(log, made.id) == ("handed_over", ["handed_over", "bounced"])


def test_a_failed_dispatch_leaves_the_household_not_sent(log, engine, clock):
    made = bulk(log, email_of(engine, clock, HOUSEHOLD))

    log.record_status(made.id, "failed", at=clock(), source="provider")

    assert status(log) == {"status": "not_sent", "mode": None}


def test_record_is_idempotent_on_the_client_id(log, engine, clock):
    contact, client_id = email_of(engine, clock, HOUSEHOLD), uuid.uuid4()

    first = bulk(log, contact, client_id=client_id)
    second = bulk(log, contact, client_id=client_id)

    assert (second.id, second.created) == (first.id, False)
    assert len(log.history(HOUSEHOLD.id)) == 1
    with pytest.raises(Refused) as refused:
        bulk(log, email_of(engine, clock, OTHER), household_id=OTHER.id, client_id=client_id)
    assert refused.value.code == "client_id_used"


def test_record_on_shares_the_callers_transaction(log, engine, clock):
    contact = email_of(engine, clock, HOUSEHOLD)

    with pytest.raises(RuntimeError), engine.begin() as conn:
        log.record_on(
            conn, household_id=HOUSEHOLD.id, channel="email", mode="bulk", sender_id=SENDER, contact_id=contact,
            language="en", message_version="0123456789ab", client_id=uuid.uuid4(), sending_account="gmail",
            status="queued",
        )
        raise RuntimeError("the queue entry failed")

    assert log.history(HOUSEHOLD.id) == []


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"contact_id": None}, "invalid_contact"),
        ({"contact_id": "another Household's"}, "invalid_contact"),
        ({"channel": "whatsapp", "mode": "personal", "sending_account": None, "email_stream": None, "provider": None, "status": None}, "invalid_contact"),
        ({"mode": "personal", "channel": "hand_delivery", "status": None, "sending_account": None, "email_stream": None, "provider": None}, "invalid_channel"),
        ({"channel": "telegram"}, "invalid_channel"),
        ({"mode": "personal"}, "invalid_mode_fields"),
    ],
)
def test_record_refuses_what_does_not_fit(log, engine, clock, changes, code):
    if changes.get("contact_id") == "another Household's":
        changes = {**changes, "contact_id": email_of(engine, clock, OTHER)}

    with pytest.raises(Refused) as refused:
        bulk(log, email_of(engine, clock, HOUSEHOLD), **changes)

    assert refused.value.code == code
    assert log.history(HOUSEHOLD.id) == []


def test_only_an_accepted_household_can_be_recorded(log, engine, clock):
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE households SET planning_status = 'proposed' WHERE id = :h"), {"h": HOUSEHOLD.id})

    with pytest.raises(NotFound):
        bulk(log, uuid.uuid4())


def test_status_query_gives_every_household_in_reach_to_join(log, engine, clock):
    bulk(log, email_of(engine, clock, HOUSEHOLD))
    with engine.connect() as conn:
        sql, params = log.status_query(conn, Reach(every=True))
        rows = {r.household_id: (r.status, r.mode) for r in conn.execute(sa.text(sql), params)}
        none_sql, none_params = log.status_query(conn, Reach())
        none = conn.execute(sa.text(none_sql), none_params).all()

    assert rows[HOUSEHOLD.id] == ("queued", "bulk")
    assert rows[OTHER.id] == ("not_sent", None)
    assert none == []
