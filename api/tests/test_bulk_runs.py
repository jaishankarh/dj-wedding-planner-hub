"""Bulk Email to chosen Households (Spec 4.5, #191): preview, confirm, list, detail and cancel, over the
HTTP API against a real PostgreSQL with the seed wedding, the fake senders and the fake scheduler. The
queue worker is the real one (`wedding-ops send-queue`, and the nudge a confirm makes)."""

import json
import re
import uuid

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, connect_gmail, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from conftest import query
from wedding_api import bulk_runs, logs, ops
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import build_cast, household_contacts, household_proposers, member_email_household, staff_id

CAST = build_cast()
PROPOSERS = household_proposers(CAST)
CONTACTS = household_contacts(CAST)
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
TOKEN = re.compile(r"/h#([A-Za-z0-9_-]{22})")
BASE = "/api/bulk-runs"


def emails_of(household):
    return [c.value for c in CONTACTS[household.key] if c.kind == "email"]


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def grant(boss, key, permission):
    made = boss.post(f"/api/access/people/{staff_id(key)}/grants", json={"permission": permission})
    assert made.status_code in (200, 201), made.text


def preview(person, **filters):
    response = person.post(f"{BASE}/preview", json=filters)
    assert response.status_code == 200, response.text
    return response.json()


def confirm(person, token, keep_ready=False):
    return person.post(BASE, json={"preview_token": token, "keep_ready": keep_ready})


def send(person, keep_ready=False, **filters):
    seen = preview(person, **filters)
    response = confirm(person, seen["preview_token"], keep_ready)
    assert response.status_code == 201, response.text
    return seen, response.json()


def ids(rows):
    return {r["household_id"] for r in rows}


def token_in(message):
    return TOKEN.search(message["text"]).group(1)


def opens(client, token):
    return client.get("/api/link/home", headers={"X-Link-Token": token}).status_code == 200


def mail(client, household):
    return [m for address in [*emails_of(household), second_address(household)] for m in outbox(client, address)]


def second_address(household):
    return f"second.{household.key}@seed.invalid"


def add_second_email(boss, household):
    made = boss.post(f"/api/households/{household.id}/contacts", json={"kind": "email", "value": second_address(household)})
    assert made.status_code == 201, made.text


def pick(seen, count=1, *, with_emails=1):
    """Recipient Households of a preview with at least `with_emails` addresses, as cast objects."""
    by_id = {str(h.id): h for h in CAST.households}
    found = [by_id[r["household_id"]] for r in seen["recipients"] if len(r["addresses"]) >= with_emails]
    assert len(found) >= count, "the seed has too few such Households"
    return found[:count]


# --- preview ---------------------------------------------------------------------------------


def test_the_preview_lists_recipients_apart_from_those_with_no_email_and_sends_nothing(boss):
    before = len(boss.get("/api/dev/outbox.json").json()["messages"])

    seen = preview(boss)

    assert seen["households"] == len(seen["recipients"]) > 0
    assert seen["emails"] == sum(len(r["addresses"]) for r in seen["recipients"])
    assert seen["no_email"] and all(r["inviter_name"] for r in seen["no_email"])
    assert not ids(seen["recipients"]) & ids(seen["no_email"])
    for row in seen["recipients"]:
        household = next(h for h in CAST.households if str(h.id) == row["household_id"])
        if household != member_email_household(CAST):  # the seed has already reached two of that one's addresses
            assert sorted(row["addresses"]) == sorted(emails_of(household))
    assert seen["account"] == "wedding_domain" and seen["going_today"] == seen["emails"] and seen["waiting_later"] == 0
    sample = seen["sample"]
    assert sample["subject"] and "(their family's private link)" in sample["text"] and not TOKEN.search(sample["text"])
    assert len(boss.get("/api/dev/outbox.json").json()["messages"]) == before


# --- confirm ---------------------------------------------------------------------------------


def test_confirm_writes_a_dispatch_and_an_email_per_address_and_sends_each_households_own_link(boss, client, dev_db):
    for household in pick(preview(boss), 2):
        add_second_email(boss, household)
    seen, run = send(boss)

    assert (run["households"], run["emails"]) == (seen["households"], seen["emails"])
    rows = query(
        dev_db,
        "SELECT d.id, d.mode, d.channel, d.sending_account, d.email_stream, d.status, d.sender_id, e.status, e.recipient"
        f" FROM invitation_dispatches d JOIN emails e ON e.id = d.email_id WHERE d.bulk_run_id = '{run['id']}'",
    )
    assert len(rows) == run["emails"]
    assert {(r[1], r[2], r[3], r[4], str(r[6])) for r in rows} == {
        ("bulk", "email", "wedding_domain", "invites", str(staff_id("super-admin")))
    }
    while query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0]:
        assert ops.main(["send-queue"]) == 0
    assert {r[0] for r in query(dev_db, f"SELECT status FROM invitation_dispatches WHERE bulk_run_id = '{run['id']}'")} == {"handed_over"}
    first, second = pick(seen, 2, with_emails=2)
    for household in (first, second):
        received = mail(client, household)
        assert len(received) == len(emails_of(household)) + 1
        tokens = {token_in(m) for m in received}
        assert len(tokens) == len(received), "each email carries its own random token"
        for token in tokens:  # and every one of them opens that Household, all at once
            opened = client.get("/api/link/home", headers={"X-Link-Token": token}).json()
            assert household.guests[0].name in json.dumps(opened)
        live = query(dev_db, f"SELECT count(*) FROM magic_links WHERE household_id = '{household.id}' AND revoked_at IS NULL")
        assert live == [(1,)], "one live Household Link, whatever the number of emails"


def test_the_email_is_in_the_households_preferred_language(boss, client, dev_db):
    assert ops.main(["translate-catalogue"]) == 0
    seen = preview(boss)
    kannada = next(h for h in pick(seen, len(seen["recipients"])) if h.guests[0].preferred_language == "kn")
    english = next(h for h in pick(seen, len(seen["recipients"])) if h.guests[0].preferred_language == "en")
    assert confirm(boss, seen["preview_token"]).status_code == 201
    while query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0]:
        assert ops.main(["send-queue"]) == 0

    assert mail(client, english)[0]["subject"] == "Our wedding invitation"
    assert mail(client, kannada)[0]["subject"] != "Our wedding invitation"


def test_the_token_is_stored_only_as_its_hash_and_never_logged(boss, client, dev_db):
    lines = []
    with logs.watch(lines.append):
        seen, run = send(boss)
    household = pick(seen)[0]
    token = token_in(mail(client, household)[0])
    address = emails_of(household)[0]

    engine = sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1))
    with engine.connect() as conn:
        tables = conn.execute(sa.text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all()
        for table in tables:
            found = conn.execute(sa.text(f'SELECT count(*) FROM "{table}" t WHERE t::text LIKE :n'), {"n": f"%{token}%"}).scalar_one()
            assert found == 0, table
    engine.dispose()
    written = json.dumps(lines)
    assert token not in written and address not in written and household.guests[0].name not in written


def test_confirming_the_same_preview_twice_makes_one_run(boss, dev_db):
    seen = preview(boss)

    first = confirm(boss, seen["preview_token"])
    second = confirm(boss, seen["preview_token"])

    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert query(dev_db, "SELECT count(*) FROM bulk_runs WHERE id = '%s'" % first.json()["id"])[0][0] == 1
    assert query(dev_db, f"SELECT count(*) FROM invitation_dispatches WHERE bulk_run_id = '{first.json()['id']}'")[0][0] == first.json()["emails"]


def test_a_preview_that_no_longer_matches_is_refused_and_nothing_is_written(boss, dev_db):
    stale = preview(boss)
    send(boss, inviter_id=str(staff_id("inviter-2")))
    before = query(dev_db, "SELECT count(*) FROM emails")[0][0]

    refused = confirm(boss, stale["preview_token"])

    assert (refused.status_code, refused.json()) == (409, {"error": "preview_stale"})
    assert query(dev_db, "SELECT count(*) FROM emails")[0][0] == before
    assert confirm(boss, str(uuid.uuid4())).status_code == 404


def test_one_failed_write_leaves_neither_dispatch_nor_queued_email(boss, dev_db, monkeypatch):
    seen = preview(boss)
    counts = "SELECT (SELECT count(*) FROM emails), (SELECT count(*) FROM invitation_dispatches), (SELECT count(*) FROM bulk_runs)"
    before = query(dev_db, counts)
    from wedding_api.dispatch import Dispatches

    real = Dispatches.record_on
    calls = []

    def fail_late(self, conn, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("boom")
        return real(self, conn, **kwargs)

    monkeypatch.setattr(Dispatches, "record_on", fail_late)
    try:
        assert confirm(boss, seen["preview_token"]).status_code == 500
    except RuntimeError:
        pass
    assert len(calls) == 3

    assert query(dev_db, counts) == before


# --- who is included -------------------------------------------------------------------------


def test_already_sent_households_are_left_out_unless_send_again(boss):
    seen, run = send(boss)

    after = preview(boss)
    again = preview(boss, send_again=True)

    assert after["households"] == 0 and after["already_sent"] >= run["households"]
    assert ids(seen["recipients"]) <= ids(again["recipients"])


def test_send_again_warns_that_earlier_links_stop_working_and_replaces_them(boss, client, dev_db):
    seen, _ = send(boss)
    household = pick(seen)[0]
    old = token_in(mail(client, household)[0])
    assert opens(client, old)

    again = preview(boss, send_again=True)

    assert again["links_replaced"] >= 1 and opens(client, old)  # the preview changes nothing
    assert confirm(boss, again["preview_token"]).status_code == 201
    while query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0]:
        assert ops.main(["send-queue"]) == 0
    new = token_in(mail(client, household)[-1])
    assert new != old and opens(client, new) and not opens(client, old)


def test_proposed_households_and_households_with_no_ceremony_are_never_included(boss, dev_db):
    household = pick(preview(boss))[0]
    proposed = query(dev_db, "SELECT id FROM households WHERE planning_status <> 'accepted'")
    query(dev_db, f"UPDATE household_invitations SET ended_at = now(), ended_by = created_by WHERE household_id = '{household.id}' RETURNING 1")
    query(dev_db, f"UPDATE individual_invitations i SET ended_at = now(), ended_by = created_by FROM guests g WHERE g.id = i.guest_id AND g.household_id = '{household.id}' RETURNING 1")

    seen = preview(boss, send_again=True)

    listed = ids(seen["recipients"]) | ids(seen["no_email"]) | ids(seen["bouncing"])
    assert str(household.id) not in listed
    assert proposed and not listed & {str(r[0]) for r in proposed}


def test_the_filters_narrow_by_side_inviter_and_ceremony(boss, dev_db):
    side = preview(boss, side="bride")
    inviter = preview(boss, inviter_id=str(staff_id("inviter-2")))
    haldi = preview(boss, ceremony_id=str(ceremony_id("haldi")))
    with_email = preview(boss, has_email=True)

    sides = {str(r[0]): r[1] for r in query(dev_db, "SELECT id, default_side FROM households")}
    proposers = {str(r[0]): str(r[1]) for r in query(dev_db, "SELECT id, proposer_id FROM households")}
    assert side["recipients"] and {sides[i] for i in ids(side["recipients"]) | ids(side["no_email"])} == {"bride"}
    assert inviter["recipients"] and {proposers[i] for i in ids(inviter["recipients"]) | ids(inviter["no_email"])} == {str(staff_id("inviter-2"))}
    assert haldi["households"] < preview(boss)["households"]
    assert with_email["no_email"] == [] and with_email["recipients"]
    bad = boss.post(f"{BASE}/preview", json={"side": "neither"})
    assert (bad.status_code, bad.json()["fields"]) == (422, {"side": "invalid_side"})


def test_bouncing_and_complained_addresses_are_listed_and_not_sent(boss, client, dev_db, monkeypatch):
    add_second_email(boss, pick(preview(boss))[0])
    seen = preview(boss)
    household = pick(seen, with_emails=2)[0]
    bounced = query(
        dev_db,
        "SELECT c.id, c.value FROM contacts c JOIN household_contacts hc ON hc.contact_id = c.id"
        f" WHERE hc.household_id = '{household.id}' AND c.kind = 'email' AND hc.removed_at IS NULL ORDER BY c.value LIMIT 1",
    )[0]
    # #192 fills this from the Contact's bounce state; until then nothing bounces.
    monkeypatch.setattr(bulk_runs, "unusable_contacts", lambda conn, contact_ids: {bounced[0]: "bouncing"} if bounced[0] in contact_ids else {})

    listed = preview(boss)
    assert confirm(boss, listed["preview_token"]).status_code == 201

    (row,) = [b for b in listed["bouncing"] if b["household_id"] == str(household.id)]
    assert (row["address"], row["state"]) == (bounced[1], "bouncing") and row["inviter_name"]
    assert listed["emails"] == seen["emails"] - 1
    assert outbox(client, bounced[1]) == []


# --- the run, its list and detail, and cancel -------------------------------------------------


def test_the_list_and_detail_show_who_when_the_filters_and_each_households_status(boss, dev_db):
    seen, run = send(boss, side="groom")

    listed = boss.get(BASE).json()["runs"]
    mine = next(r for r in listed if r["id"] == run["id"])
    detail = boss.get(f"{BASE}/{run['id']}").json()

    assert mine["started_by"]["name"] and mine["started_at"] and mine["filters"]["side"] == "groom"
    assert sum(mine["counts"].values()) == run["emails"]
    assert ids(detail["households"]) == ids(seen["recipients"])
    assert all(h["emails"][0]["status"] for h in detail["households"])
    assert boss.get(f"{BASE}/{uuid.uuid4()}").status_code == 404


def test_cancel_withdraws_only_queued_emails(boss, dev_db, client):
    connect_gmail(boss)
    assert boss.put("/api/settings/sending-account", json={"account": "gmail"}).status_code == 200
    assert boss.put("/api/settings/email-budget", json={"daily_budget": 3}).status_code == 200

    seen, run = send(boss)
    queued = query(dev_db, f"SELECT count(*) FROM invitation_dispatches WHERE bulk_run_id = '{run['id']}' AND status = 'queued'")[0][0]
    assert 0 < queued < run["emails"]

    result = boss.post(f"{BASE}/{run['id']}/cancel")

    assert result.status_code == 200, result.text
    assert result.json()["cancelled"] == queued
    counts = boss.get(f"{BASE}/{run['id']}").json()["counts"]
    assert counts["cancelled"] == queued and counts["handed_over"] == run["emails"] - queued and counts["queued"] == 0
    assert query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0] == 0
    assert boss.post(f"{BASE}/{run['id']}/cancel").json()["cancelled"] == 0
    assert boss.get(f"{BASE}/{run['id']}").json()["cancelled_at"]
    again = preview(boss)  # a cancelled email never told anyone: its Household can be sent to
    assert again["households"] > 0


def test_on_gmail_the_preview_says_how_many_go_today_and_how_many_wait(boss):
    connect_gmail(boss)
    boss.put("/api/settings/sending-account", json={"account": "gmail"})
    boss.put("/api/settings/email-budget", json={"daily_budget": 5})

    seen = preview(boss)

    assert seen["account"] == "gmail" and seen["going_today"] == 5 and seen["waiting_later"] == seen["emails"] - 5


def test_a_run_is_refused_when_the_sending_account_is_not_ready(boss, dev_db):
    connect_gmail(boss)
    boss.put("/api/settings/sending-account", json={"account": "gmail"})
    seen = preview(boss)
    query(dev_db, "UPDATE sending_account_settings SET gmail_state = 'grant_refused' WHERE id = 1 RETURNING 1")
    runs_before = query(dev_db, "SELECT count(*) FROM bulk_runs")[0][0]

    refused = confirm(boss, seen["preview_token"])

    assert (refused.status_code, refused.json()) == (409, {"error": "account_not_ready"})
    assert preview(boss)["account_ready"] is False
    assert query(dev_db, "SELECT count(*) FROM bulk_runs")[0][0] == runs_before


# --- the Hot Period --------------------------------------------------------------------------


def test_keep_ready_adds_a_six_hour_hot_period_the_hot_periods_screen_shows(boss, clock):
    _, run = send(boss, keep_ready=True)

    period = next(p for p in boss.get("/api/hot-periods").json()["hot_periods"] if p["name"].startswith("Bulk send"))
    assert period["state"] == "active" and period["schedule"] == "in_place"
    from datetime import datetime

    assert (datetime.fromisoformat(period["ends_at"]) - datetime.fromisoformat(period["starts_at"])).total_seconds() == 6 * 3600
    assert run["hot_period"] == "added"


def test_without_keep_ready_no_hot_period_is_added(boss):
    before = len(boss.get("/api/hot-periods").json()["hot_periods"])

    _, run = send(boss)

    assert run["hot_period"] is None and len(boss.get("/api/hot-periods").json()["hot_periods"]) == before


# --- retries and the link ---------------------------------------------------------------------


def on_gmail(boss, budget=2000):
    connect_gmail(boss)
    boss.put("/api/settings/sending-account", json={"account": "gmail"})
    boss.put("/api/settings/email-budget", json={"daily_budget": budget})


def hand_over_again(dev_db, run, household):
    """As if the worker died after the provider took the email and before the status was written."""
    query(dev_db, f"UPDATE emails SET status = 'queued', handed_over_at = NULL WHERE id IN (SELECT email_id FROM invitation_dispatches WHERE bulk_run_id = '{run['id']}' AND household_id = '{household.id}') RETURNING 1")
    query(dev_db, f"UPDATE invitation_dispatches SET status = 'queued' WHERE bulk_run_id = '{run['id']}' AND household_id = '{household.id}' RETURNING 1")


def of_household(dev_db, run, household_id, columns="d.status"):
    return query(
        dev_db,
        f"SELECT {columns} FROM invitation_dispatches d JOIN emails e ON e.id = d.email_id"
        f" WHERE d.bulk_run_id = '{run['id']}' AND d.household_id = '{household_id}'",
    )


def waiting_household(boss, dev_db):
    """A run held after its first email (Gmail budget 1): (preview, run, a Household still waiting)."""
    on_gmail(boss, budget=1)
    seen, run = send(boss)
    waiting = query(
        dev_db,
        f"SELECT household_id FROM invitation_dispatches d WHERE bulk_run_id = '{run['id']}' GROUP BY household_id"
        " HAVING bool_and(status = 'queued') ORDER BY household_id LIMIT 1",
    )[0][0]
    return seen, run, next(h for h in CAST.households if str(h.id) == str(waiting))


def let_the_rest_go(boss):
    boss.put("/api/settings/email-budget", json={"daily_budget": 2000})
    assert ops.main(["send-queue"]) == 0


def test_a_retried_hand_over_sends_a_working_link_and_never_kills_a_delivered_one(boss, client, dev_db):
    on_gmail(boss)
    seen, run = send(boss)
    household = pick(seen)[0]
    delivered = {token_in(m) for m in mail(client, household)}

    hand_over_again(dev_db, run, household)
    assert ops.main(["send-queue"]) == 0

    received = mail(client, household)
    assert len(received) == 2 * len(emails_of(household))
    tokens = {token_in(m) for m in received}
    assert delivered < tokens and len(tokens) == len(received)
    assert all(opens(client, t) for t in tokens)


def test_revoking_the_household_link_stops_every_emails_token(boss, client, dev_db):
    on_gmail(boss)
    seen, run = send(boss)
    household = pick(seen)[0]
    hand_over_again(dev_db, run, household)
    assert ops.main(["send-queue"]) == 0
    tokens = {token_in(m) for m in mail(client, household)}
    assert len(tokens) > 1

    assert boss.post(f"/api/households/{household.id}/links/revoke", json={}).status_code == 200

    assert not any(opens(client, t) for t in tokens)


def test_a_link_revoked_while_emails_wait_is_not_brought_back(boss, client, dev_db):
    on_gmail(boss)
    seen, run = send(boss)
    household = pick(seen)[0]
    revoked = boss.post(f"/api/households/{household.id}/links/revoke", json={})
    assert revoked.status_code == 200, revoked.text
    token = token_in(mail(client, household)[0])
    hand_over_again(dev_db, run, household)
    before = len(mail(client, household))

    assert ops.main(["send-queue"]) == 0

    assert not opens(client, token) and len(mail(client, household)) == before
    assert set(of_household(dev_db, run, household.id, "d.status, e.error_code")) == {("cancelled", "link_revoked")}


def test_a_personal_invitation_sent_after_confirm_cancels_the_waiting_email_and_keeps_its_link(boss, client, dev_db, clock):
    _, run, household = waiting_household(boss, dev_db)
    clock.advance(minutes=1)
    personal = boss.post(f"/api/households/{household.id}/invitation/compose", json={}).json()["household_link"].split("#")[1]
    before = len(mail(client, household))

    let_the_rest_go(boss)

    assert opens(client, personal) and len(mail(client, household)) == before
    assert set(of_household(dev_db, run, household.id, "d.status, e.status, e.error_code")) == {("cancelled", "cancelled", "link_replaced")}
    detail = boss.get(f"{BASE}/{run['id']}").json()
    emails = next(h for h in detail["households"] if h["household_id"] == str(household.id))["emails"]
    assert {(e["status"], e["reason"]) for e in emails} == {("cancelled", "link_replaced")}
    history = boss.get(f"/api/households/{household.id}/dispatches").json()["dispatches"]
    assert history[0]["events"][-1]["detail_code"] == "link_replaced"


def test_compose_does_not_call_a_cancelled_bulk_email_already_sent(boss, dev_db):
    _, run, household = waiting_household(boss, dev_db)

    assert boss.post(f"{BASE}/{run['id']}/cancel").status_code == 200

    seen = boss.get(f"/api/households/{household.id}/invitation/compose").json()
    assert seen["last_dispatch"] is None


def test_a_household_removed_or_uninvited_while_waiting_gets_nothing(boss, client, dev_db):
    connect_gmail(boss)
    boss.put("/api/settings/sending-account", json={"account": "gmail"})
    boss.put("/api/settings/email-budget", json={"daily_budget": 1})
    seen, run = send(boss)
    waiting = query(
        dev_db,
        f"SELECT household_id FROM invitation_dispatches WHERE bulk_run_id = '{run['id']}' AND status = 'queued' GROUP BY household_id LIMIT 1",
    )[0][0]
    household = next(h for h in CAST.households if str(h.id) == str(waiting))
    removed = boss.post(f"/api/households/{household.id}/remove", json={"reason": "duplicate"})
    assert removed.status_code == 200, removed.text
    before = len(mail(client, household))

    boss.put("/api/settings/email-budget", json={"daily_budget": 2000})
    assert ops.main(["send-queue"]) == 0

    assert len(mail(client, household)) == before
    assert {r[0] for r in query(dev_db, f"SELECT status FROM invitation_dispatches WHERE bulk_run_id = '{run['id']}' AND household_id = '{waiting}' AND status <> 'handed_over'")} == {"cancelled"}


def test_the_wedding_card_goes_as_a_link_and_is_recorded(boss, client, dev_db):
    query(dev_db, "UPDATE ceremony_assets SET shared_by_default = true WHERE kind = 'card' RETURNING 1")
    seen, run = send(boss)
    rows = query(dev_db, f"SELECT DISTINCT d.household_id, da.how, a.ceremony_id, a.shared_by_default FROM invitation_dispatches d JOIN dispatch_assets da ON da.dispatch_id = d.id JOIN ceremony_assets a ON a.id = da.asset_id WHERE d.bulk_run_id = '{run['id']}'")
    assert rows and {r[1] for r in rows} == {"linked"} and all(r[3] for r in rows)
    household = next(h for h in CAST.households if str(h.id) == str(rows[0][0]))
    assert "/ceremony-assets/" in mail(client, household)[0]["text"]


# --- access -----------------------------------------------------------------------------------

ROUTES = [("GET", f"{BASE}/options"), ("POST", f"{BASE}/preview"), ("POST", BASE), ("GET", BASE), ("GET", f"{BASE}/{uuid.uuid4()}"), ("POST", f"{BASE}/{uuid.uuid4()}/cancel")]


@pytest.mark.parametrize("who", ["admin-1", "coordinator-1", "inviter-1"])
def test_without_bulk_send_every_bulk_route_is_403_with_no_data(make_client, who):
    person = signed_in(make_client, who)

    for method, path in ROUTES:
        response = person.request(method, path, json={} if method == "POST" else None)
        assert (response.status_code, response.json()) == (403, FORBIDDEN), f"{method} {path}"


def test_signed_out_every_bulk_route_is_401(client):
    for method, path in ROUTES:
        assert client.request(method, path, json={} if method == "POST" else None).status_code == 401


def test_a_bulk_send_holder_with_only_a_circle_sees_and_cancels_only_that_circle(boss, make_client, dev_db):
    grant(boss, "inviter-2", "bulk_send")
    inviter = signed_in(make_client, "inviter-2")
    connect_gmail(boss)
    boss.put("/api/settings/sending-account", json={"account": "gmail"})
    boss.put("/api/settings/email-budget", json={"daily_budget": 1})
    seen, run = send(boss)
    theirs = {str(r[0]) for r in query(dev_db, f"SELECT id FROM households WHERE proposer_id = '{staff_id('inviter-2')}'")}
    theirs |= {str(r[0]) for r in query(dev_db, f"SELECT household_id FROM circle_entries WHERE inviter_id = '{staff_id('inviter-2')}' AND removed_at IS NULL")}
    outside = ids(seen["recipients"]) - theirs
    assert outside and ids(seen["recipients"]) & theirs

    mine = preview(inviter, send_again=True)
    detail = inviter.get(f"{BASE}/{run['id']}").json()

    assert ids(mine["recipients"]) | ids(mine["no_email"]) <= theirs
    assert ids(detail["households"]) <= theirs and detail["households"]
    assert sum(detail["counts"].values()) == sum(len(h["emails"]) for h in detail["households"])
    assert not any(str(h.id) in json.dumps(detail) for h in CAST.households if str(h.id) in outside)
    cancelled = inviter.post(f"{BASE}/{run['id']}/cancel").json()["cancelled"]
    assert cancelled <= sum(detail["counts"].values())
    still = {str(r[0]) for r in query(dev_db, f"SELECT household_id FROM invitation_dispatches WHERE bulk_run_id = '{run['id']}' AND status = 'queued'")}
    assert still and not still & theirs


def test_an_inviter_sees_the_bulk_dispatch_on_their_circle(boss, make_client, dev_db):
    seen, run = send(boss)
    theirs = next(h for h in pick(seen, len(seen["recipients"])) if PROPOSERS[h.key] == "inviter-2")

    history = signed_in(make_client, "inviter-2").get(f"/api/households/{theirs.id}/dispatches").json()

    assert history["invitation_status"] == {"status": "sent", "mode": "bulk"}
    assert history["dispatches"][0]["mode"] == "bulk" and history["dispatches"][0]["status"] == "handed_over"
