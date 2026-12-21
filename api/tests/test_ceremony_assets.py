"""Ceremony Assets (Spec 3.2, #178; ADR-033): one multipart upload through the API (4 MB cap), list and remove
an unfinished one, through the HTTP API against a real PostgreSQL with the seed wedding and the fake storage.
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


MAX = 4 * 1024 * 1024  # ADR-033: Lambda's 6 MB request limit counts the file after base64 encoding


def upload(person, ceremony=MEHENDI, data=PNG, content_type="image/png", file_name="Mürhūrtham card (final).png", **fields):
    """The one upload request: the file plus kind, label and (optionally) language as multipart form fields."""
    form = {"kind": "card", "label": "Wedding card, Kannada", **fields}
    return person.post(f"/api/ceremonies/{ceremony}/assets", data=form, files={"file": (file_name, data, content_type)})


def unfinished(dev_db, ceremony=MEHENDI, status="uploading"):
    """A row an older version left behind (its upload never finished or failed): the only way to get one now."""
    from conftest import query

    asset_id = uuid.uuid4()
    query(
        dev_db,
        "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes, original_file_name, uploaded_by, failure_code)"
        f" SELECT '{asset_id}', '{ceremony}', 'card', 'Old', '{status}', 'ceremony-assets/{asset_id.hex}/old.png', 'image/png', 5, 'old.png', id,"
        f" {'NULL' if status == 'uploading' else repr('size_mismatch')} FROM users LIMIT 1",
    )
    return str(asset_id)


def listing(person, ceremony=MEHENDI):
    return person.get(f"/api/ceremonies/{ceremony}/assets")


def upload_ready(person, ceremony=MEHENDI, data=PNG, content_type="image/png", **change):
    done = upload(person, ceremony, data, content_type, **change)
    assert done.status_code == 201, done.text
    return done.json()


def test_an_admin_uploads_a_card_in_one_request_and_it_is_served_at_its_public_address(admin):
    done = upload(admin)

    assert done.status_code == 201
    asset = done.json()
    assert (asset["status"], asset["kind"], asset["label"], asset["size"]) == ("ready", "card", "Wedding card, Kannada", len(PNG))
    assert asset["content_type"] == "image/png" and asset["language"] is None and asset["failure"] is None
    served = admin.get(asset["address"])
    assert served.status_code == 200 and served.content == PNG
    assert served.headers["content-type"] == "image/png"
    assert [a["id"] for a in listing(admin).json()["assets"]] == [asset["id"]]


def test_a_language_can_be_chosen_at_upload(admin):
    assert upload(admin, language="kn").json()["language"] == "kn"
    assert upload(admin, language=None).json()["language"] is None


def stored(admin, include_seed=False):
    """Files in the public bucket, not counting the seed's sample files (unless asked)."""
    seeded = {uuid.uuid5(SEED_NAMESPACE, f"ceremony-asset:{a[0]}").hex for a in ASSETS}
    files = (p for p in (admin.app.state.providers.storage.root / "public").rglob("*") if p.is_file() and not p.name.endswith("~content-type"))
    return sorted(p for p in files if include_seed or p.parent.name not in seeded)


# ---- Refused, and nothing kept --------------------------------------------------------------------


@pytest.mark.parametrize(
    "fields, content_type, code",
    [
        ({"kind": "poster"}, "image/png", "unknown_kind"),
        ({}, "image/svg+xml", "type_not_allowed"),
        ({}, "text/html", "type_not_allowed"),
        ({}, "video/mp4", "type_not_allowed"),  # a Card is not an MP4
        ({"kind": "video"}, "image/png", "type_not_allowed"),  # a Video is only MP4
        ({"label": "  "}, "image/png", "invalid_label"),
        ({"label": "x" * 81}, "image/png", "invalid_label"),
        ({"language": "fr"}, "image/png", "unknown_language"),
        ({"surprise": "1"}, "image/png", "invalid_request"),
    ],
)
def test_a_bad_kind_type_label_or_language_is_refused_and_creates_nothing(admin, fields, content_type, code):
    refused = upload(admin, content_type=content_type, **fields)

    assert (refused.status_code, refused.json()) == (422, {"error": code})
    assert listing(admin).json() == {"assets": []} and stored(admin) == []


def test_an_empty_file_or_a_request_with_no_file_or_not_multipart_is_refused(admin):
    base = f"/api/ceremonies/{MEHENDI}/assets"

    assert (upload(admin, data=b"").status_code, upload(admin, data=b"").json()) == (422, {"error": "invalid_size"})
    assert admin.post(base, data={"kind": "card", "label": "L"}).json() == {"error": "invalid_request"}
    assert admin.post(base, json={"kind": "card", "label": "L"}).json() == {"error": "invalid_request"}
    assert listing(admin).json() == {"assets": []}


@pytest.mark.parametrize(
    "data, content_type",
    [
        (HTML, "image/jpeg"),  # an HTML file named .jpg
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>" + b"0" * 80, "image/png"),  # a renamed SVG
        (PDF, "image/png"),
        (PNG, "application/pdf"),
    ],
)
def test_bytes_that_are_not_the_declared_type_are_refused_and_nothing_is_stored(admin, data, content_type):
    refused = upload(admin, data=data, content_type=content_type)

    assert refused.status_code == 422
    body = refused.json()
    assert body["error"] == "content_mismatch" and body["message"]
    assert listing(admin).json() == {"assets": []}
    assert stored(admin) == []


def test_the_cap_is_four_megabytes_and_a_file_of_exactly_that_size_is_accepted(admin):
    from wedding_api.uploads import MAX_UPLOAD_BYTES

    assert MAX_UPLOAD_BYTES == MAX == 4 * 1024 * 1024
    exact = PNG + b"\x00" * (MAX - len(PNG))

    assert upload(admin, data=exact).status_code == 201


@pytest.mark.parametrize("extra", [1, 3 * 1024 * 1024])
def test_a_file_over_the_cap_is_refused_with_413_without_echoing_it_and_nothing_is_stored(admin, extra):
    big = PNG + b"\x00" * (MAX - len(PNG) + extra)

    refused = upload(admin, data=big, label="Zyxwv big one", file_name="Zyxwv-big.png")

    assert (refused.status_code, refused.json()) == (413, {"error": "file_too_large"})
    assert "Zyxwv" not in refused.text
    assert listing(admin).json() == {"assets": []} and stored(admin) == []


def test_a_video_over_the_cap_is_refused_the_same_way(admin):
    refused = upload(admin, data=MP4 + b"\x00" * MAX, content_type="video/mp4", kind="video", file_name="clip.mp4")

    assert (refused.status_code, refused.json()) == (413, {"error": "file_too_large"})


def test_the_storage_being_down_refuses_with_502_and_keeps_no_row(admin, monkeypatch):
    from wedding_api.providers import ProviderError

    def down(*a, **k):
        raise ProviderError("down")

    monkeypatch.setattr(admin.app.state.providers.storage, "put", down)

    refused = upload(admin)

    assert (refused.status_code, refused.json()) == (502, {"error": "storage_unavailable"})
    assert listing(admin).json() == {"assets": []}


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


# ---- Listing and removing ------------------------------------------------------------------------


def test_the_list_shows_kind_size_uploader_and_time_and_an_address_only_once_ready(admin, boss, dev_db):
    ready = upload_ready(boss, label="Card")
    old = unfinished(dev_db)

    assets = {a["label"]: a for a in listing(admin).json()["assets"]}

    assert (assets["Card"]["kind"], assets["Card"]["size"], assets["Card"]["status"]) == ("card", len(PNG), "ready")
    assert assets["Card"]["uploaded_by"] == boss.get("/api/auth/me").json()["name"] and assets["Card"]["uploaded_at"]
    assert assets["Card"]["address"] == ready["address"]
    assert (assets["Old"]["status"], assets["Old"]["address"], assets["Old"]["id"]) == ("uploading", None, old)


def test_a_video_uploads_and_is_served_with_its_type(admin):
    ready = upload_ready(admin, data=MP4, content_type="video/mp4", kind="video", file_name="clip.mp4")

    served = admin.get(ready["address"])
    assert served.headers["content-type"] == "video/mp4" and served.content == MP4


def test_removing_an_unfinished_or_failed_leftover_deletes_its_row_and_any_file(admin, dev_db):
    leftovers = [unfinished(dev_db), unfinished(dev_db, status="failed")]
    storage = admin.app.state.providers.storage
    key = f"ceremony-assets/{uuid.UUID(leftovers[0]).hex}/old.png"
    storage.put("public", key, PNG, content_type="image/png")

    for asset_id in leftovers:
        assert admin.delete(f"/api/ceremonies/{MEHENDI}/assets/{asset_id}").status_code == 204

    assert listing(admin).json() == {"assets": []}
    assert stored(admin) == []


def test_a_ready_asset_is_not_removed_by_this_endpoint(admin):
    ready = upload_ready(admin)

    refused = admin.delete(f"/api/ceremonies/{MEHENDI}/assets/{ready['id']}")

    assert (refused.status_code, refused.json()) == (409, {"error": "asset_is_ready"})
    assert admin.get(ready["address"]).status_code == 200


# ---- Access --------------------------------------------------------------------------------------


def test_inviters_may_list_but_not_upload_or_remove(admin, inviter, dev_db):
    ready = upload_ready(admin)
    pending = unfinished(dev_db)

    listed = listing(inviter)
    assert listed.status_code == 200 and {a["id"] for a in listed.json()["assets"]} == {ready["id"], pending}
    assert upload(inviter).status_code == 403
    assert inviter.delete(f"/api/ceremonies/{MEHENDI}/assets/{pending}").status_code == 403
    assert len(listing(admin).json()["assets"]) == 2
    assert len(stored(admin)) == 1


def _each_endpoint(person, asset_id):
    base = f"/api/ceremonies/{MEHENDI}/assets"
    return [
        person.get(base),
        person.post(base, data={"kind": "card", "label": "L"}, files={"file": ("a.png", PNG, "image/png")}),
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


def test_an_asset_id_from_one_ceremony_cannot_be_removed_through_another(admin, dev_db):
    asset_id = unfinished(dev_db, MEHENDI)

    assert admin.delete(f"/api/ceremonies/{RECEPTION}/assets/{asset_id}").status_code == 404
    assert admin.delete(f"/api/ceremonies/not-a-uuid/assets/{asset_id}").status_code == 404
    assert [a["kind"] for a in listing(admin, HALDI).json()["assets"]] == []
    assert admin.delete(f"/api/ceremonies/{MEHENDI}/assets/{asset_id}").status_code == 204


def test_an_upload_to_an_unknown_ceremony_or_a_removed_one_is_not_found_and_stores_nothing(admin):
    assert upload(admin, "00000000-0000-4000-8000-000000000000").status_code == 404
    assert upload(admin, "not-a-uuid").status_code == 404
    assert stored(admin) == []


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
    upload(admin, label=label, file_name=name, data=HTML, content_type="image/jpeg")  # refused: content
    upload(admin, label=label, file_name=name, kind="poster")  # refused: kind
    upload(admin, label=label, file_name=name, data=PNG + b"\x00" * MAX)  # refused: size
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
