"""The Triage Inbox thin slice (Spec 5.3, #287).

A raw email goes in through the fake inbound provider's dev route (`POST /api/dev/inbound`, as the
dev-only "Receive an email" form sends it); the Triage module files it as a **Reply**, matched to
exactly one accepted Household by its sender's email Contact or Unmatched. Staff holding **Handle
Replies** read it in the Triage Inbox. Each test checks what the API shows each seeded person,
never the parser's internals.
"""

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers, staff_id

CAST = build_cast("standard")
KNOWN = CAST.households[0]  # the Known Seed Guest's Household, accepted under inviter-1
OTHER = next(h for h in CAST.households if household_proposers(CAST)[h.key] == "inviter-2")
PROPOSED_EMAIL = "nair.family@seed.invalid"  # a seeded Proposed Household's Contact (seed_proposals)
UNKNOWN = "son.in.law@work.seed.invalid"


def raw_email(sender, subject="Re: Invitation", text="We are 4, coming on 13th by Shatabdi.", html=None, headers=""):
    head = f"From: Ravi <{sender}>\r\nTo: rsvp@dev.invalid\r\nSubject: {subject}\r\nDate: Mon, 04 Jan 2027 08:30:00 +0530\r\n"
    head += "Message-ID: <abc123@mail.seed.invalid>\r\nIn-Reply-To: <invite-1@dev.invalid>\r\n" + headers
    if html is not None:
        return head + "MIME-Version: 1.0\r\nContent-Type: text/html; charset=utf-8\r\n\r\n" + html
    return head + "MIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n" + text


def receive(client, raw, message_id=None):
    response = client.post("/api/dev/inbound", json={"raw": raw, **({"message_id": message_id} if message_id else {})})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


def inbox(c, **filters):
    r = c.get("/api/replies", params=filters)
    assert r.status_code == 200, r.text
    return r.json()


def mine(c, reply_id, **filters):
    return next(r for r in inbox(c, **filters)["replies"] if r["id"] == reply_id)


# --- matching -------------------------------------------------------------------------------


def test_a_reply_from_the_known_households_only_email_is_matched_and_unread(client, who):
    filed = receive(client, raw_email(KNOWN_SEED_GUEST["email"].upper()))

    row = mine(who("admin-1"), filed["reply_id"])

    assert row["match"] == "matched" and row["state"] == "unread"
    assert row["household"]["name"].startswith(KNOWN.family_name)
    assert row["from"] == KNOWN_SEED_GUEST["email"] and row["subject"] == "Re: Invitation"
    assert row["received_at"]


def test_an_address_shared_by_two_households_is_unmatched_several(client, who):
    admin = who("admin-1")
    shared = admin.post(f"/api/households/{OTHER.id}/contacts", json={"kind": "email", "value": KNOWN_SEED_GUEST["email"]})
    assert shared.status_code == 201, shared.text

    row = mine(admin, receive(client, raw_email(KNOWN_SEED_GUEST["email"]))["reply_id"])

    assert row["match"] == "unmatched_several" and row["household"] is None


def test_an_unknown_address_and_a_proposed_households_contact_are_unmatched_none(client, who):
    admin = who("admin-1")
    unknown = receive(client, raw_email(UNKNOWN))["reply_id"]
    proposed = receive(client, raw_email(PROPOSED_EMAIL), message_id="other-message")["reply_id"]

    assert mine(admin, unknown)["match"] == "unmatched_none"
    assert mine(admin, proposed)["match"] == "unmatched_none" and mine(admin, proposed)["household"] is None


def test_refiling_the_same_provider_message_id_changes_nothing(client, who):
    first = receive(client, raw_email(UNKNOWN), message_id="ses-1")
    admin = who("admin-1")
    admin.post(f"/api/replies/{first['reply_id']}/resolve")
    before = inbox(admin)

    again = receive(client, raw_email(KNOWN_SEED_GUEST["email"], subject="changed"), message_id="ses-1")

    assert again == {"reply_id": first["reply_id"], "filed": False}
    assert inbox(admin) == before


# --- reading, resolving, filters ------------------------------------------------------------


def test_opening_a_reply_shows_it_and_marks_it_read(client, who):
    reply_id = receive(client, raw_email(KNOWN_SEED_GUEST["email"], text="Amma needs a wheelchair."))["reply_id"]
    admin = who("admin-1")

    view = admin.get(f"/api/replies/{reply_id}")

    assert view.status_code == 200, view.text
    body = view.json()
    assert body["text"].strip() == "Amma needs a wheelchair." and body["truncated"] is False
    assert body["subject"] == "Re: Invitation" and body["from"] == KNOWN_SEED_GUEST["email"]
    assert body["sent_at"].startswith("2027-01-04T03:00:00")
    assert body["state"] == "read"
    household = body["household"]
    assert household["name"].startswith(KNOWN.family_name)
    assert {k: household[k] for k in ("id", "side", "inviter")} == {"id": str(KNOWN.id), "side": KNOWN.side, "inviter": "Nikhil Fakename"}
    assert mine(admin, reply_id)["state"] == "read"


def test_resolve_and_unresolve(client, who):
    reply_id = receive(client, raw_email(UNKNOWN))["reply_id"]
    admin = who("admin-1")

    resolved = admin.post(f"/api/replies/{reply_id}/resolve")
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["state"] == "resolved"
    assert resolved.json()["resolved_by"] == {"id": str(staff_id("admin-1")), "name": "Arvind Seedwell"}

    reopened = admin.post(f"/api/replies/{reply_id}/unresolve")
    assert reopened.status_code == 200 and reopened.json()["state"] == "unread"
    assert reopened.json()["resolved_by"] is None
    assert admin.post("/api/replies/00000000-0000-0000-0000-000000000000/resolve").status_code == 404
    assert admin.get("/api/replies/not-a-uuid").status_code == 404


def test_filters_counts_and_unread_first(client, who):
    admin = who("admin-1")
    baseline = inbox(admin)["counts"]
    matched = receive(client, raw_email(KNOWN_SEED_GUEST["email"]), message_id="m1")["reply_id"]
    unmatched = receive(client, raw_email(UNKNOWN), message_id="m2")["reply_id"]
    admin.post(f"/api/replies/{matched}/resolve")

    counts = inbox(admin)["counts"]
    assert counts["all"] == baseline["all"] + 2
    assert counts["unread"] == baseline["unread"] + 1 and counts["resolved"] == baseline["resolved"] + 1
    assert counts["matched"] == baseline["matched"] + 1 and counts["unmatched"] == baseline["unmatched"] + 1
    assert {r["state"] for r in inbox(admin, state="resolved")["replies"]} == {"resolved"}
    assert {r["state"] for r in inbox(admin, state="unread")["replies"]} == {"unread"}
    assert {r["match"] for r in inbox(admin, match="matched")["replies"]} == {"matched"}
    assert all(r["match"] != "matched" for r in inbox(admin, match="unmatched")["replies"])
    assert unmatched in [r["id"] for r in inbox(admin, match="unmatched", state="unread")["replies"]]
    states = [r["state"] for r in inbox(admin)["replies"]]
    assert states == sorted(states, key=lambda s: s != "unread")  # Unread first
    assert admin.get("/api/replies", params={"state": "bogus"}).status_code == 422

    summary = admin.get("/api/replies/summary").json()
    assert summary["unread"] == counts["unread"] and summary["unmatched"] == counts["unmatched"]
    assert summary["oldest_unmatched_at"]


# --- who may --------------------------------------------------------------------------------


def test_an_inviter_without_handle_replies_is_refused_and_signed_out_is_401(client, who, make_client):
    reply_id = receive(client, raw_email(UNKNOWN))["reply_id"]
    inviter = who("inviter-1")
    for method, path in [
        ("GET", "/api/replies"), ("GET", "/api/replies/summary"), ("GET", f"/api/replies/{reply_id}"),
        ("POST", f"/api/replies/{reply_id}/resolve"), ("POST", f"/api/replies/{reply_id}/unresolve"),
    ]:
        assert inviter.request(method, path).status_code == 403, path
        assert make_client().request(method, path).status_code == 401, path


def test_a_coordinator_reads_replies_and_sees_the_household_name_but_not_the_household(client, who):
    reply_id = receive(client, raw_email(KNOWN_SEED_GUEST["email"]))["reply_id"]
    coordinator = who("coordinator-1")

    view = coordinator.get(f"/api/replies/{reply_id}").json()

    assert view["household"]["name"].startswith(KNOWN.family_name) and "id" not in view["household"]
    assert str(KNOWN.id) not in coordinator.get("/api/replies").text
    assert coordinator.get(f"/api/households/{KNOWN.id}").status_code in (403, 404)
    assert coordinator.post(f"/api/replies/{reply_id}/resolve").json()["state"] == "resolved"


def test_an_inviter_granted_handle_replies_sees_no_id_of_a_household_outside_their_circle(client, who):
    grant = who("super-admin").post(f"/api/access/people/{staff_id('inviter-2')}/grants", json={"permission": "handle_replies"})
    assert grant.status_code in (200, 201), grant.text
    inviter = who("inviter-2")
    reply_id = receive(client, raw_email(KNOWN_SEED_GUEST["email"]))["reply_id"]

    view = inviter.get(f"/api/replies/{reply_id}").json()

    assert view["household"]["name"].startswith(KNOWN.family_name) and "id" not in view["household"]
    assert str(KNOWN.id) not in inviter.get(f"/api/replies/{reply_id}").text
    assert inviter.get(f"/api/circle/{KNOWN.id}").status_code == 404  # outside their Circle


# --- text -----------------------------------------------------------------------------------


def test_text_over_100_kb_is_cut_with_a_note(client, who):
    long_text = "x" * (100 * 1024 + 500)
    reply_id = receive(client, raw_email(UNKNOWN, text=long_text))["reply_id"]

    body = who("admin-1").get(f"/api/replies/{reply_id}").json()

    assert body["truncated"] is True
    assert len(body["text"].encode()) <= 100 * 1024


def test_html_only_mail_shows_as_text(client, who):
    html = "<html><body><p>We are <b>4</b>.</p><p>Arriving on 13th</p><script>alert(1)</script></body></html>"
    reply_id = receive(client, raw_email(UNKNOWN, html=html))["reply_id"]

    text = who("admin-1").get(f"/api/replies/{reply_id}").json()["text"]

    assert "We are 4." in text and "Arriving on 13th" in text
    assert "<" not in text and "alert" not in text


def test_a_message_with_no_usable_sender_is_filed_unmatched(client, who):
    raw = "Subject: hello\r\nContent-Type: text/plain\r\n\r\nbody"
    reply_id = receive(client, raw)["reply_id"]

    row = mine(who("admin-1"), reply_id)

    assert row["match"] == "unmatched_none" and row["from"] == ""


# --- logs (ADR-021) -------------------------------------------------------------------------


def test_no_sender_subject_or_text_in_any_log_line(client, who):
    subject, text = "Shatabdi tickets for Amma", "Coach C4 seat 21, she needs a wheelchair"
    admin = who("admin-1")
    with logs.capture() as lines:
        reply_id = receive(client, raw_email(KNOWN_SEED_GUEST["email"], subject=subject, text=text))["reply_id"]
        receive(client, raw_email(UNKNOWN, subject=subject, text=text), message_id="m-unknown")
        inbox(admin)
        admin.get(f"/api/replies/{reply_id}")
        admin.post(f"/api/replies/{reply_id}/resolve")

    written = "\n".join(str(line) for line in lines).lower()
    assert lines, "filing and reading should log ids and outcomes"
    for secret in (KNOWN_SEED_GUEST["email"], UNKNOWN, subject, text, "shatabdi", "wheelchair"):
        assert secret.lower() not in written
    assert any(line.get("event") == "reply filed" and line.get("match") == "matched" for line in lines)


# --- seed -----------------------------------------------------------------------------------


def test_the_seed_wedding_has_a_matched_an_unmatched_and_a_resolved_reply(who):
    from wedding_api.seed_replies import reply_id

    rows = {r["id"]: r for r in inbox(who("admin-1"))["replies"]}

    assert rows[str(reply_id("known-unread"))]["match"] == "matched"
    assert rows[str(reply_id("known-unread"))]["household"]["name"].startswith(KNOWN.family_name)
    assert rows[str(reply_id("unknown-unread"))]["match"] == "unmatched_none"
    assert rows[str(reply_id("other-resolved"))]["state"] == "resolved"
