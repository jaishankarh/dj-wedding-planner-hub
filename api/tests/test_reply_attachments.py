"""Reply attachments (Spec 5.3, #293).

Images and PDFs (up to 10 MB each, at most 10 per Reply) are stored in the private bucket under
`reply-attachments/` through the storage provider; other types and oversize files are listed by name
and type only. The Reply view gives each stored one a 5-minute signed link. File names never reach a
log line (ADR-021).
"""

from email.message import EmailMessage
from urllib.parse import parse_qs, urlparse

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs

JPEG = b"\xff\xd8\xff\xe0" + b"jpeg-bytes" * 10
PDF = b"%PDF-1.7\n" + b"pdf-bytes" * 10
TEN_MB = 10 * 1024 * 1024


def email_with(attachments, sender="son.in.law@work.seed.invalid"):
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "rsvp@dev.invalid"
    message["Subject"] = "Tickets"
    message.set_content("Tickets attached.")
    for data, maintype, subtype, name in attachments:
        message.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return message.as_string()


@pytest.fixture
def admin(make_client):
    c = make_client()
    sign_in_as(c, "admin-1")
    return c


def file_reply(client, raw, message_id=None):
    r = client.post("/api/dev/inbound", json={"raw": raw, **({"message_id": message_id} if message_id else {})})
    assert r.status_code == 200, r.text
    return r.json()["reply_id"]


def by_name(view):
    return {a["file_name"]: a for a in view["attachments"]}


def test_images_and_pdfs_are_stored_and_others_listed_only(client, admin):
    raw = email_with([
        (JPEG, "image", "jpeg", "ticket.jpg"),
        (PDF, "application", "pdf", "itinerary.pdf"),
        (b"\xff\xd8" + b"x" * (TEN_MB + 1), "image", "jpeg", "huge.jpg"),
        (b"PK\x03\x04docx", "application", "vnd.openxmlformats-officedocument.wordprocessingml.document", "letter.docx"),
    ])
    view = admin.get(f"/api/replies/{file_reply(client, raw)}").json()

    files = by_name(view)
    assert set(files) == {"ticket.jpg", "itinerary.pdf", "huge.jpg", "letter.docx"}
    assert files["ticket.jpg"]["stored"] and files["ticket.jpg"]["content_type"] == "image/jpeg"
    assert files["itinerary.pdf"]["stored"] and files["itinerary.pdf"]["size"] == len(PDF)
    for name in ("huge.jpg", "letter.docx"):
        assert files[name]["stored"] is False and files[name]["url"] is None
    assert admin.get(files["ticket.jpg"]["url"]).content == JPEG
    assert admin.get(files["itinerary.pdf"]["url"]).content == PDF


def test_at_most_ten_are_stored_per_reply(client, admin):
    raw = email_with([(JPEG, "image", "jpeg", f"photo-{n}.jpg") for n in range(12)])
    view = admin.get(f"/api/replies/{file_reply(client, raw)}").json()

    assert len(view["attachments"]) == 12
    assert sum(a["stored"] for a in view["attachments"]) == 10


def test_signed_links_expire_after_five_minutes(client, admin):
    view = admin.get(f"/api/replies/{file_reply(client, email_with([(JPEG, 'image', 'jpeg', 'ticket.jpg')]))}").json()
    url = view["attachments"][0]["url"]
    storage = admin.app.state.providers.storage  # the app that made the link and serves it

    expires = int(parse_qs(urlparse(url).query)["expires"][0])
    assert expires - storage._now() == pytest.approx(300, abs=2)
    later = expires + 1
    storage._now = lambda: later
    assert admin.get(url).status_code == 403


def test_a_caller_without_handle_replies_gets_no_link(client, make_client):
    reply_id = file_reply(client, email_with([(JPEG, "image", "jpeg", "ticket.jpg")]))
    inviter = make_client()
    sign_in_as(inviter, "inviter-1")

    assert inviter.get(f"/api/replies/{reply_id}").status_code == 403


def test_refiling_stores_nothing_twice(client, admin, dev_db):
    raw = email_with([(JPEG, "image", "jpeg", "ticket.jpg")])
    first = file_reply(client, raw, message_id="ses-att")
    again = file_reply(client, raw, message_id="ses-att")

    assert first == again
    assert len(admin.get(f"/api/replies/{first}").json()["attachments"]) == 1


def test_attachment_file_names_never_reach_a_log_line(client, admin):
    secret_name = "Amma-wheelchair-ticket.jpg"
    with logs.capture() as lines:
        reply_id = file_reply(client, email_with([(JPEG, "image", "jpeg", secret_name), (b"x", "application", "zip", "medical-report.zip")]))
        admin.get(f"/api/replies/{reply_id}")

    written = "\n".join(str(line) for line in lines).lower()
    assert lines
    for secret in (secret_name, "medical-report", "wheelchair"):
        assert secret.lower() not in written
    assert any(line.get("event") == "reply filed" and line.get("stored") == 1 for line in lines)
