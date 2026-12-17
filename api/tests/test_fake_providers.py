"""What only the fakes do: keep files on local disk, check link expiry on the
dev-only route, and keep an outbox that tests and the dev page can read."""

from fastapi.testclient import TestClient

from wedding_api.app import create_app
from wedding_api.settings import load_settings


def dev_app(tmp_path):
    app = create_app(load_settings({"APP_ENV": "dev", "FAKE_PROVIDER_DIR": str(tmp_path)}))
    return app, TestClient(app)


def test_fake_storage_keeps_files_on_local_disk(tmp_path):
    app, _ = dev_app(tmp_path)

    app.state.providers.storage.put("private", "proofs/p1.jpg", b"jpeg")

    assert (tmp_path / "storage" / "private" / "proofs" / "p1.jpg").read_bytes() == b"jpeg"


def test_fake_link_stops_working_once_expired(tmp_path):
    app, client = dev_app(tmp_path)
    storage = app.state.providers.storage
    storage.put("private", "a.txt", b"a", content_type="text/plain")

    live = client.get(storage.link("private", "a.txt", expires_in=60))
    expired = client.get(storage.link("private", "a.txt", expires_in=0))

    assert live.status_code == 200
    assert live.headers["content-type"].startswith("text/plain")
    assert expired.status_code == 403


def test_fake_link_refuses_a_tampered_signature_or_another_key(tmp_path):
    app, client = dev_app(tmp_path)
    storage = app.state.providers.storage
    storage.put("private", "a.txt", b"a")
    storage.put("private", "b.txt", b"b")
    link = storage.link("private", "a.txt")

    assert client.get(link[:-4] + "0000").status_code == 403
    assert client.get(link.replace("/a.txt", "/b.txt")).status_code == 403


def test_fake_link_to_a_deleted_file_is_not_found(tmp_path):
    app, client = dev_app(tmp_path)
    storage = app.state.providers.storage
    storage.put("public", "card.png", b"png")
    link = storage.link("public", "card.png")
    storage.delete("public", "card.png")

    assert client.get(link).status_code == 404


def test_fake_email_outbox_is_readable_by_tests_and_on_the_dev_page(tmp_path):
    app, client = dev_app(tmp_path)

    sent = app.state.providers.email.send("rsvp", "aunt@example.test", "RSVP received", "Thank you <3")

    [message] = app.state.providers.email.messages()
    assert message["provider_message_id"] == sent.provider_message_id
    assert message["stream"] == "rsvp"
    page = client.get("/api/dev/outbox")
    assert page.status_code == 200
    assert "aunt@example.test" in page.text
    assert "Thank you &lt;3" in page.text
