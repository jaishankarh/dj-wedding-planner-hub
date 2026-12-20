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


# --- Direct uploads and public files on the dev routes (Spec 3.2, #177) -----------------------

ASSET = "ceremony-assets/9b1e0c4d5f6a7b8c9d0e1f2a3b4c5d6e/save-the-date.png"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24


def upload(client, form, data, **change):
    fields = {**form.fields, **change}
    return client.post(form.url, data=fields, files={"file": ("save-the-date.png", data, "image/png")})


def test_fake_upload_route_stores_a_matching_upload(tmp_path):
    app, client = dev_app(tmp_path)
    storage = app.state.providers.storage
    form = storage.upload_form("public", ASSET, content_type="image/png", content_disposition="inline", max_size=100)

    response = upload(client, form, PNG)

    assert form.url == "/api/dev/uploads/public"
    assert response.status_code == 204
    assert storage.get("public", ASSET) == PNG


def test_fake_upload_route_refuses_a_tampered_signature(tmp_path):
    app, client = dev_app(tmp_path)
    storage = app.state.providers.storage
    form = storage.upload_form("public", ASSET, content_type="image/png", content_disposition="inline", max_size=100)
    signature = form.fields["x-fake-signature"]

    response = upload(client, form, PNG, **{"x-fake-signature": signature[:-4] + "0000"})

    assert response.status_code == 403
    assert not (tmp_path / "storage" / "public" / ASSET).exists()


def test_fake_public_file_is_served_like_the_asset_path_on_cloudfront(tmp_path):
    app, client = dev_app(tmp_path)
    storage = app.state.providers.storage
    storage.put("public", ASSET, PNG, content_type="image/png")

    response = client.get(storage.public_address("public", ASSET))

    assert response.status_code == 200
    assert response.content == PNG
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-robots-tag"] == "noindex"
    assert response.headers["content-security-policy"] == "sandbox"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_fake_public_route_serves_only_the_public_asset_paths(tmp_path):
    app, client = dev_app(tmp_path)
    storage = app.state.providers.storage
    storage.put("public", "index.html", b"<html>")
    storage.put("public", ASSET, PNG)
    storage.delete("public", ASSET)

    assert client.get("/api/dev/public/index.html").status_code == 404
    assert client.get("/api/dev/public/" + ASSET).status_code == 404


def test_fake_public_address_uses_the_app_origin_when_one_is_set(tmp_path):
    app = create_app(
        load_settings({"APP_ENV": "dev", "FAKE_PROVIDER_DIR": str(tmp_path), "APP_ORIGIN": "http://127.0.0.1:5173"})
    )

    assert app.state.providers.storage.public_address("public", ASSET) == (
        "http://127.0.0.1:5173/api/dev/public/" + ASSET
    )
