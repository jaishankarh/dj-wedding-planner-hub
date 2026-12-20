"""Object storage contract: the same behaviour from the fake and from S3 (under moto)."""

import json
import time

import pytest

from wedding_api import logs
from wedding_api.providers import (
    PRIVATE_LINK_SECONDS,
    PRIVATE_UPLOAD_PREFIXES,
    ObjectNotFound,
    ProviderError,
    check_upload_path,
    private_upload_key,
)


def test_put_then_get_returns_the_same_bytes(storage):
    storage.put("private", "proofs/a.pdf", b"%PDF-1.7 hello", content_type="application/pdf")

    assert storage.get("private", "proofs/a.pdf") == b"%PDF-1.7 hello"


def test_getting_a_missing_file_raises_object_not_found(storage):
    with pytest.raises(ObjectNotFound):
        storage.get("private", "nothing/here.txt")


def test_delete_removes_the_file_and_deleting_again_is_harmless(storage):
    storage.put("private", "tickets/t1.pdf", b"ticket")

    storage.delete("private", "tickets/t1.pdf")
    storage.delete("private", "tickets/t1.pdf")

    with pytest.raises(ObjectNotFound):
        storage.get("private", "tickets/t1.pdf")


def test_private_and_public_buckets_are_separate(storage):
    storage.put("public", "assets/card.png", b"public card")
    storage.put("private", "assets/card.png", b"private copy")

    assert storage.get("public", "assets/card.png") == b"public card"
    assert storage.get("private", "assets/card.png") == b"private copy"
    storage.delete("public", "assets/card.png")
    assert storage.get("private", "assets/card.png") == b"private copy"


def test_a_time_limited_link_serves_the_file(provider_harness):
    storage = provider_harness.storage
    storage.put("private", "vouchers/hotel stay.pdf", b"voucher bytes", content_type="application/pdf")

    status, body = provider_harness.fetch(storage.link("private", "vouchers/hotel stay.pdf", expires_in=60))

    assert (status, body) == (200, b"voucher bytes")


@pytest.mark.parametrize("bucket, key", [("secret", "a.txt"), ("private", "../a.txt"), ("private", "/a.txt")])
def test_unknown_buckets_and_escaping_keys_are_refused(storage, bucket, key):
    with pytest.raises(ProviderError):
        storage.put(bucket, key, b"x")


# Storage purpose (Spec 0.2, #158): a file stored for a purpose is encrypted with that purpose's key.


def test_a_file_put_for_id_proofs_is_stored_with_the_id_proofs_key(provider_harness):
    storage = provider_harness.storage
    storage.put("private", "proofs/p1.jpg", b"masked proof", content_type="image/jpeg", purpose="id_proofs")

    assert provider_harness.stored_purpose("private", "proofs/p1.jpg") == "id_proofs"
    assert storage.get("private", "proofs/p1.jpg") == b"masked proof"


def test_a_file_put_without_a_purpose_uses_the_bucket_default(provider_harness):
    provider_harness.storage.put("private", "tickets/t1.pdf", b"ticket")

    assert provider_harness.stored_purpose("private", "tickets/t1.pdf") is None


def test_a_file_put_for_id_proofs_then_again_without_one_loses_the_purpose(provider_harness):
    storage = provider_harness.storage
    storage.put("private", "proofs/p1.jpg", b"masked proof", purpose="id_proofs")
    storage.put("private", "proofs/p1.jpg", b"replaced")

    assert provider_harness.stored_purpose("private", "proofs/p1.jpg") is None


@pytest.mark.parametrize("bucket, purpose", [("private", "health_notes"), ("private", "bills"), ("public", "id_proofs")])
def test_purposes_other_than_id_proofs_in_the_private_bucket_are_refused(storage, bucket, purpose):
    with pytest.raises(ProviderError):
        storage.put(bucket, "proofs/p1.jpg", b"x", purpose=purpose)

    with pytest.raises(ObjectNotFound):
        storage.get(bucket, "proofs/p1.jpg")


# --- Direct uploads, stat, first bytes and public addresses (Spec 3.2, #177) ------------------

CARD_KEY = "ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/wedding-card.png"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 56  # 64 bytes, starts like a PNG


def card_form(storage, key=CARD_KEY, max_size=1000):
    return storage.upload_form(
        "public", key, content_type="image/png", content_disposition='inline; filename="wedding-card.png"',
        max_size=max_size,
    )


def test_a_matching_direct_upload_is_stored_with_its_content_type(provider_harness):
    storage = provider_harness.storage
    form = card_form(storage)

    status = provider_harness.upload(form, PNG)

    assert 200 <= status < 300
    assert storage.get("public", CARD_KEY) == PNG
    info = storage.stat("public", CARD_KEY)
    assert (info.size, info.content_type) == (len(PNG), "image/png")


def test_an_upload_form_lasts_five_minutes(provider_harness):
    form = card_form(provider_harness.storage)

    assert 295 <= form.expires_at - time.time() <= 305
    assert form.fields["key"] == CARD_KEY and form.fields["Content-Type"] == "image/png"


@pytest.mark.parametrize(
    "change",
    [
        {"key": "ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/other.png"},
        {"key": "index.html"},
        {"Content-Type": "text/html"},
    ],
    ids=["another-key", "the-app-shell", "another-type"],
)
def test_an_upload_that_changes_the_key_or_type_is_refused_and_stores_nothing(provider_harness, change):
    storage = provider_harness.storage
    form = card_form(storage)

    status = provider_harness.upload(form, PNG, change=change)

    assert status in (400, 403)
    for key in {CARD_KEY, change.get("key", CARD_KEY)}:
        with pytest.raises(ObjectNotFound):
            storage.stat("public", key)


@pytest.mark.parametrize("data", [b"", PNG + b"x" * 1000], ids=["empty", "over-the-cap"])
def test_an_upload_outside_the_size_range_is_refused(provider_harness, data):
    storage = provider_harness.storage

    status = provider_harness.upload(card_form(storage, max_size=1000), data)

    assert status in (400, 403)
    with pytest.raises(ObjectNotFound):
        storage.stat("public", CARD_KEY)


def test_an_upload_form_older_than_five_minutes_is_refused(provider_harness):
    storage = provider_harness.storage
    form = card_form(storage)

    status = provider_harness.upload(form, PNG, at=time.time() + 301)

    assert status in (400, 403)
    with pytest.raises(ObjectNotFound):
        storage.stat("public", CARD_KEY)


def test_stat_of_a_missing_file_raises_object_not_found(storage):
    with pytest.raises(ObjectNotFound):
        storage.stat("public", CARD_KEY)


def test_first_bytes_reads_only_the_start_of_a_file(storage):
    storage.put("public", CARD_KEY, PNG + b"rest of a big video", content_type="image/png")

    assert storage.first_bytes("public", CARD_KEY, 8) == PNG[:8]
    assert storage.first_bytes("public", CARD_KEY, 10_000) == PNG + b"rest of a big video"


def test_first_bytes_of_an_empty_or_missing_file(storage):
    storage.put("public", CARD_KEY, b"", content_type="image/png")
    assert storage.first_bytes("public", CARD_KEY, 16) == b""
    storage.delete("public", CARD_KEY)
    with pytest.raises(ObjectNotFound):
        storage.first_bytes("public", CARD_KEY, 16)


def test_a_public_address_is_permanent_and_ends_with_the_key(provider_harness):
    storage = provider_harness.storage
    key = "ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/card one.png"

    address = storage.public_address("public", key)

    assert address == storage.public_address("public", key)
    assert address.startswith(provider_harness.public_origin + "/")
    assert address.endswith("/ceremony-assets/0f3c9a7e21d84b6f9e0a1b2c3d4e5f60/card%20one.png")
    assert "?" not in address, "no expiry, no signature: the address never changes"


@pytest.mark.parametrize(
    "bucket, key",
    [("private", CARD_KEY), ("public", "index.html"), ("public", "assets/index-3f9a.js"), ("public", "../x")],
    ids=["private-bucket", "the-app-shell", "the-app-code", "escaping"],
)
def test_public_addresses_are_refused_outside_the_public_asset_paths(storage, bucket, key):
    with pytest.raises(ProviderError):
        storage.public_address(bucket, key)


def test_direct_uploads_are_refused_for_the_private_bucket_and_outside_the_asset_paths(storage):
    for bucket, key in (("private", CARD_KEY), ("public", "index.html")):
        with pytest.raises(ProviderError):
            storage.upload_form(bucket, key, content_type="image/png", content_disposition="inline", max_size=10)


def test_storage_logs_carry_no_key_file_name_or_form_field(provider_harness):
    storage = provider_harness.storage

    with logs.capture() as lines:
        form = card_form(storage)
        provider_harness.upload(form, PNG)
        provider_harness.upload(card_form(storage), PNG, change={"Content-Type": "text/html"})
        storage.stat("public", CARD_KEY)
        storage.first_bytes("public", CARD_KEY, 8)
        storage.public_address("public", CARD_KEY)
        storage.delete("public", CARD_KEY)

    text = json.dumps(lines)
    for secret in ["0f3c9a7e21d84b6f9e0a1b2c3d4e5f60", "wedding-card", *form.fields.values()]:
        assert secret not in text


# --- Private uploads and short-lived links (Spec 7.1, #238) ------------------------------------

INVOICE_KEY = "invoices/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/hotel-folio.pdf"
BILL_KEY = "bills/1a2b3c4d5e6f47a8b9c0d1e2f3a4b5c6/cab-bill.jpg"
PDF = b"%PDF-1.7\n" + b"0" * 55  # 64 bytes, starts like a PDF


def private_form(storage, key=INVOICE_KEY, content_type="application/pdf", max_size=1000):
    return storage.upload_form(
        "private", key, content_type=content_type, content_disposition='attachment; filename="invoice.pdf"',
        max_size=max_size,
    )


def link_lifetime(url: str) -> int:
    """Seconds a link works for, read from the link itself (the fake's or S3's own form)."""
    from urllib.parse import parse_qs, urlparse

    query = {k.lower(): v[0] for k, v in parse_qs(urlparse(url).query).items()}
    if "x-amz-expires" in query:
        return int(query["x-amz-expires"])
    return int(query["expires"]) - int(time.time())


@pytest.mark.parametrize("key, content_type", [(INVOICE_KEY, "application/pdf"), (BILL_KEY, "image/jpeg")])
def test_a_direct_upload_to_a_private_upload_prefix_is_stored(provider_harness, key, content_type):
    storage = provider_harness.storage

    status = provider_harness.upload(private_form(storage, key, content_type), PDF)

    assert 200 <= status < 300
    assert storage.get("private", key) == PDF
    assert storage.stat("private", key).content_type == content_type
    with pytest.raises(ObjectNotFound):
        storage.stat("public", key)


@pytest.mark.parametrize(
    "key",
    [
        "proofs/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/proof.jpg",  # not a private upload prefix
        "tickets/t1.pdf",
        "invoices/hotel-folio.pdf",  # no random id
        "invoices/9b1e4c2a/hotel-folio.pdf",  # id too short
        "invoices/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/",  # no name
        "invoices/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/a/b.pdf",  # nested
        "invoices/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/hotel folio.pdf",  # not ascii-safe
        "invoices/9B1E4C2A7D3F48E6A0B5C1D2E3F40516/hotel-folio.pdf",  # id not lower-case hex
        "ceremony-assets/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/card.png",  # a public path, in the private bucket
    ],
)
def test_private_upload_forms_are_refused_outside_the_private_upload_keys(storage, key):
    with pytest.raises(ProviderError):
        private_form(storage, key)


def test_public_upload_forms_are_refused_for_private_upload_prefixes(storage):
    with pytest.raises(ProviderError):
        storage.upload_form("public", INVOICE_KEY, content_type="application/pdf", content_disposition="inline", max_size=10)


@pytest.mark.parametrize(
    "change",
    [
        {"key": "invoices/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/other.pdf"},
        {"key": BILL_KEY},
        {"Content-Type": "text/html"},
        {"Content-Disposition": "inline"},
    ],
    ids=["another-key", "another-prefix", "another-type", "another-disposition"],
)
def test_a_private_upload_that_changes_its_form_is_refused_and_stores_nothing(provider_harness, change):
    storage = provider_harness.storage

    status = provider_harness.upload(private_form(storage), PDF, change=change)

    assert status in (400, 403)
    for key in {INVOICE_KEY, change.get("key", INVOICE_KEY)}:
        with pytest.raises(ObjectNotFound):
            storage.stat("private", key)


@pytest.mark.parametrize("data", [b"", PDF + b"x" * 1000], ids=["empty", "over-the-cap"])
def test_a_private_upload_outside_the_size_range_is_refused(provider_harness, data):
    storage = provider_harness.storage

    status = provider_harness.upload(private_form(storage, max_size=1000), data)

    assert status in (400, 403)
    with pytest.raises(ObjectNotFound):
        storage.stat("private", INVOICE_KEY)


def test_a_private_upload_form_lasts_five_minutes_then_is_refused(provider_harness):
    storage = provider_harness.storage
    form = private_form(storage)

    assert 295 <= form.expires_at - time.time() <= 305
    assert provider_harness.upload(form, PDF, at=time.time() + 301) in (400, 403)
    with pytest.raises(ObjectNotFound):
        storage.stat("private", INVOICE_KEY)


@pytest.mark.parametrize("asked", [60, 300, 900, 86_400])
def test_links_to_private_uploads_last_at_most_five_minutes(provider_harness, asked):
    storage = provider_harness.storage
    storage.put("private", INVOICE_KEY, PDF, content_type="application/pdf")

    url = storage.link("private", INVOICE_KEY, expires_in=asked)

    assert link_lifetime(url) <= min(asked, PRIVATE_LINK_SECONDS)
    assert link_lifetime(url) >= min(asked, PRIVATE_LINK_SECONDS) - 5
    assert provider_harness.fetch(url) == (200, PDF)


def test_public_addresses_are_refused_for_private_uploads(storage):
    storage.put("private", INVOICE_KEY, PDF, content_type="application/pdf")

    with pytest.raises(ProviderError):
        storage.public_address("private", INVOICE_KEY)


def test_private_storage_logs_carry_no_key_or_file_name(provider_harness):
    storage = provider_harness.storage

    with logs.capture() as lines:
        form = private_form(storage)
        provider_harness.upload(form, PDF)
        provider_harness.upload(private_form(storage), PDF, change={"Content-Type": "text/html"})
        storage.stat("private", INVOICE_KEY)
        storage.link("private", INVOICE_KEY, expires_in=60)
        storage.delete("private", INVOICE_KEY)

    text = json.dumps(lines)
    for secret in ["9b1e4c2a7d3f48e6a0b5c1d2e3f40516", "hotel-folio", "invoice.pdf", *form.fields.values()]:
        assert secret not in text


# The key maker (not a provider method): the one way domain code names a private upload.


@pytest.mark.parametrize(
    "prefix, name, safe",
    [
        ("invoices/", "Hotel Folio (final).PDF", "Hotel-Folio-final-.PDF"),
        ("bills/", "ಬಿಲ್ 12.jpg", "12.jpg"),
        ("bills/", "../../etc/passwd", "etc-passwd"),
        ("invoices/", "ಬಿಲ್", "file"),
    ],
)
def test_private_upload_keys_are_a_prefix_a_random_id_and_an_ascii_safe_name(prefix, name, safe):
    import re

    key = private_upload_key(prefix, name)

    assert re.fullmatch(re.escape(prefix) + r"[0-9a-f]{32}/" + re.escape(safe), key)
    assert key != private_upload_key(prefix, name)
    check_upload_path("private", key)


def test_private_upload_keys_only_for_named_prefixes():
    with pytest.raises(ProviderError):
        private_upload_key("proofs/", "a.pdf")


def test_the_private_upload_prefixes_are_invoices_and_bills():
    assert PRIVATE_UPLOAD_PREFIXES == ("invoices/", "bills/")
