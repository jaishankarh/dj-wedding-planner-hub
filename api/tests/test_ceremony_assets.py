"""Ceremony Assets (Spec 3.2, #178): start an upload, the browser's upload to the storage form, confirm,
list and remove, through the HTTP API against a real PostgreSQL with the seed wedding and the fake storage.
admin-1 and the Super Admin hold Manage Invitations; inviter-1 holds Send to Circle; coordinator-1 neither."""

import dataclasses
import logging
import uuid

import pytest

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api.seed_ceremonies import ASSETS, ceremony_id
from wedding_api.seed_data import SEED_NAMESPACE

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 120
PDF = b"%PDF-1.7\n" + b"0" * 200
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200
HTML = b"<!doctype html><script>alert(1)</script>" + b"0" * 100
MEHENDI = str(ceremony_id("mehendi"))  # no seeded assets
MUHURTHAM = str(ceremony_id("muhurtham"))  # has the seeded card and clip
HALDI = str(ceremony_id("haldi"))  # Date to be announced
RECEPTION = str(ceremony_id("reception"))  # has a seeded card


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def admin(make_client):
    return signed_in(make_client, "admin-1")


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


@pytest.fixture
def inviter(make_client):
    return signed_in(make_client, "inviter-1")


@pytest.fixture
def coordinator(make_client):
    return signed_in(make_client, "coordinator-1")


def start(person, ceremony=MEHENDI, **change):
    body = {"kind": "card", "label": "Wedding card, Kannada", "file_name": "Mürhūrtham card (final).png",
            "content_type": "image/png", "size": len(PNG), **change}
    return person.post(f"/api/ceremonies/{ceremony}/assets", json=body)


def send_file(person, started, data=PNG, content_type="image/png"):
    form = started.json()["upload"]
    return person.post(form["url"], data=form["fields"], files={"file": ("x", data, content_type)})


def confirm(person, asset_id, ceremony=MEHENDI):
    return person.post(f"/api/ceremonies/{ceremony}/assets/{asset_id}/confirm")


def listing(person, ceremony=MEHENDI):
    return person.get(f"/api/ceremonies/{ceremony}/assets")


def upload_ready(person, ceremony=MEHENDI, data=PNG, content_type="image/png", **change):
    started = start(person, ceremony, content_type=content_type, size=len(data), **change)
    assert started.status_code == 201, started.text
    assert send_file(person, started, data, content_type).status_code == 204
    done = confirm(person, started.json()["asset"]["id"], ceremony)
    assert done.status_code == 200, done.text
    return done.json()


def test_an_admin_uploads_a_card_confirms_it_and_it_is_served_at_its_public_address(admin):
    started = start(admin)

    assert started.status_code == 201
    asset = started.json()["asset"]
    assert (asset["status"], asset["kind"], asset["label"], asset["size"]) == ("uploading", "card", "Wedding card, Kannada", len(PNG))
    assert send_file(admin, started).status_code == 204

    done = confirm(admin, asset["id"])

    assert done.status_code == 200
    ready = done.json()
    assert ready["status"] == "ready" and ready["content_type"] == "image/png"
    served = admin.get(ready["address"])
    assert served.status_code == 200 and served.content == PNG
    assert served.headers["content-type"] == "image/png"
    assert [a["id"] for a in listing(admin).json()["assets"]] == [asset["id"]]


def stored(admin, include_seed=False):
    """Files in the public bucket, not counting the seed's sample files (unless asked)."""
    seeded = {uuid.uuid5(SEED_NAMESPACE, f"ceremony-asset:{a[0]}").hex for a in ASSETS}
    files = (p for p in (admin.app.state.providers.storage.root / "public").rglob("*") if p.is_file() and not p.name.endswith("~content-type"))
    return sorted(p for p in files if include_seed or p.parent.name not in seeded)


# ---- Refused before upload -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "change, code",
    [
        ({"kind": "poster"}, "unknown_kind"),
        ({"content_type": "image/svg+xml"}, "type_not_allowed"),
        ({"content_type": "text/html"}, "type_not_allowed"),
        ({"content_type": "video/mp4"}, "type_not_allowed"),  # a Card is not an MP4
        ({"kind": "video"}, "type_not_allowed"),  # a Video is only MP4
        ({"size": 15 * 1024 * 1024 + 1}, "too_large"),
        ({"kind": "video", "content_type": "video/mp4", "size": 50 * 1024 * 1024 + 1}, "too_large"),
        ({"size": 0}, "invalid_size"),
        ({"size": "12"}, "invalid_size"),
        ({"label": "  "}, "invalid_label"),
        ({"label": "x" * 81}, "invalid_label"),
    ],
)
def test_a_start_with_a_bad_kind_type_size_or_label_is_refused_and_creates_nothing(admin, change, code):
    refused = start(admin, **change)

    assert (refused.status_code, refused.json()) == (422, {"error": code})
    assert listing(admin).json() == {"assets": []}


def test_the_size_caps_are_allowed_exactly(admin):
    assert start(admin, size=15 * 1024 * 1024).status_code == 201
    assert start(admin, kind="video", content_type="video/mp4", size=50 * 1024 * 1024, file_name="clip.mp4").status_code == 201


def test_an_unknown_ceremony_is_not_found(admin):
    assert start(admin, ceremony="00000000-0000-4000-8000-000000000000").status_code == 404
    assert listing(admin, "not-a-uuid").status_code == 404


def test_assets_can_be_uploaded_for_a_ceremony_whose_date_is_to_be_announced(admin):
    ready = upload_ready(admin, HALDI)

    assert ready["status"] == "ready"
    assert [a["id"] for a in listing(admin, HALDI).json()["assets"]] == [ready["id"]]


# ---- The key -------------------------------------------------------------------------------------


def test_keys_are_random_ascii_safe_and_never_reused_and_the_original_name_is_kept_for_staff(admin):
    first = upload_ready(admin, file_name="Mürhūrtham card (final).png")
    second = upload_ready(admin, file_name="Mürhūrtham card (final).png")

    keys = [a["address"].split("/api/dev/public/")[1] for a in (first, second)]
    assert keys[0] != keys[1]
    for key in keys:
        prefix, token, name = key.split("/")
        assert prefix == "ceremony-assets" and len(token) == 32 and int(token, 16) >= 0  # 128 bits
        assert name == "Murhurtham-card-final.png"
        assert name.isascii()
    assert first["file_name"] == "Mürhūrtham card (final).png"


def test_a_hostile_file_name_cannot_change_the_key_or_the_extension(admin):
    ready = upload_ready(admin, file_name="../../x/evil.html")

    key = ready["address"].split("/api/dev/public/")[1]
    assert key.startswith("ceremony-assets/") and key.count("/") == 2 and key.endswith(".png") and ".." not in key


# ---- Confirm -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "data, content_type, reason",
    [
        (HTML, "image/jpeg", "content_mismatch"),  # an HTML file named .jpg
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>" + b"0" * 80, "image/png", "content_mismatch"),  # a renamed SVG
        (PDF, "image/png", "content_mismatch"),
        (PNG, "application/pdf", "content_mismatch"),
    ],
)
def test_bytes_that_are_not_the_declared_type_fail_the_asset_and_leave_no_served_file(admin, data, content_type, reason):
    started = start(admin, content_type=content_type, size=len(data))
    assert send_file(admin, started, data, content_type).status_code == 204

    failed = confirm(admin, started.json()["asset"]["id"])

    assert failed.status_code == 422
    body = failed.json()
    assert (body["error"], body["reason"], body["asset"]["status"], body["asset"]["address"]) == ("upload_failed", reason, "failed", None)
    assert body["message"] and body["asset"]["failure"]["code"] == reason
    assert stored(admin) == []
    assert listing(admin).json()["assets"][0]["status"] == "failed"


def test_a_file_of_a_different_size_than_declared_fails_the_asset_and_is_deleted(admin):
    started = start(admin, size=len(PNG))
    storage = admin.app.state.providers.storage
    storage.put("public", started.json()["upload"]["fields"]["key"], PNG + b"extra", content_type="image/png")  # past the form's own range

    failed = confirm(admin, started.json()["asset"]["id"])

    assert failed.status_code == 422 and failed.json()["reason"] == "size_mismatch"
    assert stored(admin) == []


def test_the_upload_form_itself_refuses_another_size(admin):
    started = start(admin)

    assert send_file(admin, started, PNG + b"more").status_code == 400
    assert stored(admin) == []


def test_confirming_before_the_file_arrived_leaves_the_asset_uploading_so_it_can_be_confirmed_later(admin):
    started = start(admin)
    asset_id = started.json()["asset"]["id"]

    early = confirm(admin, asset_id)

    assert (early.status_code, early.json()) == (409, {"error": "not_uploaded"})
    assert listing(admin).json()["assets"][0]["status"] == "uploading"
    assert send_file(admin, started).status_code == 204
    assert confirm(admin, asset_id).json()["status"] == "ready"


def test_confirming_twice_is_harmless_and_a_failed_asset_cannot_be_confirmed_again(admin):
    ready = upload_ready(admin)
    assert confirm(admin, ready["id"]).json()["address"] == ready["address"]

    started = start(admin, content_type="image/jpeg", size=len(HTML))
    send_file(admin, started, HTML, "image/jpeg")
    assert confirm(admin, started.json()["asset"]["id"]).status_code == 422
    assert confirm(admin, started.json()["asset"]["id"]).status_code == 409


# ---- Listing and removing ------------------------------------------------------------------------


def test_the_list_shows_kind_size_uploader_and_time_and_an_address_only_once_ready(admin, boss):
    ready = upload_ready(boss, label="Card")
    pending = start(admin, label="Clip", kind="video", content_type="video/mp4", size=len(MP4), file_name="clip.mp4").json()["asset"]

    assets = {a["label"]: a for a in listing(admin).json()["assets"]}

    assert (assets["Card"]["kind"], assets["Card"]["size"], assets["Card"]["status"]) == ("card", len(PNG), "ready")
    assert assets["Card"]["uploaded_by"] == boss.get("/api/auth/me").json()["name"] and assets["Card"]["uploaded_at"]
    assert assets["Card"]["address"] == ready["address"]
    assert (assets["Clip"]["status"], assets["Clip"]["address"], assets["Clip"]["id"]) == ("uploading", None, pending["id"])


def test_a_video_uploads_and_is_served_with_its_type(admin):
    ready = upload_ready(admin, data=MP4, content_type="video/mp4", kind="video", file_name="clip.mp4")

    served = admin.get(ready["address"])
    assert served.headers["content-type"] == "video/mp4" and served.content == MP4


def test_removing_an_unfinished_or_failed_upload_deletes_it_and_its_file(admin):
    unfinished = start(admin).json()["asset"]
    failed_start = start(admin, content_type="image/jpeg", size=len(HTML))
    send_file(admin, failed_start, HTML, "image/jpeg")
    confirm(admin, failed_start.json()["asset"]["id"])
    half = start(admin)
    send_file(admin, half)

    for asset_id in (unfinished["id"], failed_start.json()["asset"]["id"], half.json()["asset"]["id"]):
        assert admin.delete(f"/api/ceremonies/{MEHENDI}/assets/{asset_id}").status_code == 204

    assert listing(admin).json() == {"assets": []}
    assert stored(admin) == []


def test_a_ready_asset_is_not_removed_by_this_endpoint(admin):
    ready = upload_ready(admin)

    refused = admin.delete(f"/api/ceremonies/{MEHENDI}/assets/{ready['id']}")

    assert (refused.status_code, refused.json()) == (409, {"error": "asset_is_ready"})
    assert admin.get(ready["address"]).status_code == 200


# ---- Access --------------------------------------------------------------------------------------


def test_inviters_may_list_but_not_start_confirm_or_remove(admin, inviter):
    ready = upload_ready(admin)
    pending = start(admin).json()["asset"]

    listed = listing(inviter)
    assert listed.status_code == 200 and {a["id"] for a in listed.json()["assets"]} == {ready["id"], pending["id"]}
    assert start(inviter).status_code == 403
    assert confirm(inviter, pending["id"]).status_code == 403
    assert inviter.delete(f"/api/ceremonies/{MEHENDI}/assets/{pending['id']}").status_code == 403
    assert len(listing(admin).json()["assets"]) == 2


def _each_endpoint(person, asset_id):
    base = f"/api/ceremonies/{MEHENDI}/assets"
    return [
        person.get(base),
        person.post(base, json={"kind": "card", "label": "L", "file_name": "a.png", "content_type": "image/png", "size": 5}),
        person.post(f"{base}/{asset_id}/confirm"),
        person.delete(f"{base}/{asset_id}"),
    ]


def test_coordinators_are_refused_everywhere_with_no_data(admin, coordinator):
    ready = upload_ready(admin, label="Secret label")

    for response in _each_endpoint(coordinator, ready["id"]):
        assert (response.status_code, response.json()) == (403, FORBIDDEN)
    assert len(listing(admin).json()["assets"]) == 1


def test_signed_out_callers_are_refused_everywhere_with_no_data(admin, client):
    ready = upload_ready(admin)

    for response in _each_endpoint(client, ready["id"]):
        assert response.status_code == 401
        assert "Secret" not in response.text and ready["id"] not in response.text


def test_an_asset_id_from_one_ceremony_cannot_be_confirmed_or_removed_through_another(admin):
    started = start(admin, MEHENDI)
    send_file(admin, started)
    asset_id = started.json()["asset"]["id"]

    assert confirm(admin, asset_id, RECEPTION).status_code == 404
    assert admin.delete(f"/api/ceremonies/{RECEPTION}/assets/{asset_id}").status_code == 404
    assert confirm(admin, asset_id, "not-a-uuid").status_code == 404
    assert [a["kind"] for a in listing(admin, HALDI).json()["assets"]] == []
    assert confirm(admin, asset_id, MEHENDI).json()["status"] == "ready"


def test_the_endpoints_are_wedding_level_and_take_no_household_id():
    from wedding_api.app import create_app  # noqa: F401  (routes only)
    from wedding_api.ceremony_assets import ceremony_assets_router
    from wedding_api.providers.registry import Providers

    router = ceremony_assets_router(None, Providers(**{f.name: None for f in dataclasses.fields(Providers)}))
    paths = {route.path for route in router.routes}

    assert len(paths) >= 3 and all("/api/ceremonies/{ceremony_id}/assets" in p for p in paths)
    assert not any("household" in p.lower() for p in paths)


# ---- Logs ----------------------------------------------------------------------------------------


def test_logs_carry_ids_kind_size_and_outcome_only_never_names_or_labels(admin, caplog):
    caplog.set_level(logging.DEBUG)
    label, name = "Zyxwv hush label", "Zyxwv-secret-name.png"
    ready = upload_ready(admin, label=label, file_name=name)
    pending = start(admin, label=label, file_name=name).json()["asset"]
    bad = start(admin, label=label, file_name=name, content_type="image/jpeg", size=len(HTML))
    send_file(admin, bad, HTML, "image/jpeg")
    confirm(admin, bad.json()["asset"]["id"])
    start(admin, kind="poster", label=label, file_name=name)
    admin.delete(f"/api/ceremonies/{MEHENDI}/assets/{pending['id']}")
    admin.delete(f"/api/ceremonies/{MEHENDI}/assets/{ready['id']}")
    listing(admin)

    lines = [r.getMessage() for r in caplog.records if r.name.startswith("wedding_api")]
    assert any("ceremony asset" in line for line in lines)
    for secret in ("Zyxwv", "hush", "secret-name", "Wedding card", ready["address"]):
        assert secret not in "\n".join(lines), secret


# ---- The seed ------------------------------------------------------------------------------------


def test_the_seed_wedding_has_sample_assets_served_at_their_addresses(admin):
    seeded = listing(admin, MUHURTHAM).json()["assets"]

    assert sorted((a["kind"], a["content_type"], a["status"]) for a in seeded) == [("card", "image/png", "ready"), ("video", "video/mp4", "ready")]
    for asset in seeded:
        served = admin.get(asset["address"])
        assert served.status_code == 200 and served.headers["content-type"] == asset["content_type"] and len(served.content) == asset["size"]
    assert [a["kind"] for a in listing(admin, RECEPTION).json()["assets"]] == ["card"]
    assert upload_ready(admin, MUHURTHAM)["address"] not in {a["address"] for a in seeded}


def test_seeding_again_adds_no_asset_and_puts_back_a_missing_file(dev_db, admin, capsys):
    from conftest import query
    from wedding_api import ops

    before = query(dev_db, "SELECT id, storage_key FROM ceremony_assets ORDER BY id")
    for path in stored(admin, include_seed=True):
        path.unlink()

    assert ops.main(["seed"]) == 0 and ops.main(["reset-and-seed"]) == 0

    assert query(dev_db, "SELECT id, storage_key FROM ceremony_assets ORDER BY id") == before
    assert len(stored(admin, include_seed=True)) == 3 and len(before) == 3
