"""Invoice and bill files are written by the API (Spec 7.1, #238; ADR-033): the shared 4 MB cap, a content-type
allow-list, unguessable keys with safe names, and short-lived signed links for reading."""

import asyncio
import io
import json
import re

import pytest
from starlette.datastructures import Headers, UploadFile
from wedding_api import logs
from wedding_api.private_uploads import (
    PrivateUploadRefused,
    read_link,
    store_private_upload,
)
from wedding_api.providers import PRIVATE_LINK_SECONDS, ObjectNotFound, ProviderError
from wedding_api.uploads import MAX_UPLOAD_BYTES, UploadTooLarge

PDF = b"%PDF-1.7\n" + b"0" * 55
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 60
KEY = re.compile(r"(invoices|bills)/[0-9a-f]{32}/[A-Za-z0-9][A-Za-z0-9._-]*")


def file(data, name="Hotel Folio (final).pdf", content_type="application/pdf"):
    return UploadFile(io.BytesIO(data), filename=name, headers=Headers({"content-type": content_type}))


def store(storage, prefix, data, **kwargs):
    return asyncio.run(store_private_upload(storage, prefix, file(data, **kwargs)))


def test_an_invoice_is_stored_privately_under_an_unguessable_key_with_a_safe_name(storage):
    stored = store(storage, "invoices/", PDF)

    assert KEY.fullmatch(stored.key) and stored.key.startswith("invoices/")
    assert stored.key.endswith("/Hotel-Folio-final-.pdf")
    assert (stored.size, stored.content_type) == (len(PDF), "application/pdf")
    assert storage.get("private", stored.key) == PDF
    assert storage.stat("private", stored.key).content_type == "application/pdf"
    with pytest.raises(ObjectNotFound):
        storage.stat("public", stored.key)


def test_a_file_whose_name_starts_with_an_underscore_can_be_read_back(provider_harness):
    storage = provider_harness.storage
    stored = store(storage, "invoices/", PDF, name="_scan.pdf")

    url = read_link(storage, stored.key)

    assert provider_harness.fetch(url) == (200, PDF)
    from test_storage_contract import link_lifetime

    assert 295 <= link_lifetime(url) <= 300


def test_two_uploads_of_the_same_file_get_different_keys(storage):
    assert store(storage, "bills/", JPEG, name="bill.jpg", content_type="image/jpeg").key != store(
        storage, "bills/", JPEG, name="bill.jpg", content_type="image/jpeg"
    ).key


@pytest.mark.parametrize(
    "data, content_type", [(PDF, "application/pdf"), (JPEG, "image/jpeg"), (PNG, "image/png")]
)
def test_the_allowed_types_are_stored(storage, data, content_type):
    assert store(storage, "bills/", data, name="x", content_type=content_type).content_type == content_type


@pytest.mark.parametrize(
    "data, content_type, code",
    [
        (PDF, "text/html", "type_not_allowed"),
        (PDF, "application/zip", "type_not_allowed"),
        (b"<html>%PDF-</html>", "application/pdf", "content_mismatch"),
        (PDF, "image/png", "content_mismatch"),
        (b"", "application/pdf", "empty_file"),
    ],
)
def test_a_file_outside_the_allow_list_or_not_what_it_claims_is_refused_and_nothing_is_stored(storage, data, content_type, code):
    with pytest.raises(PrivateUploadRefused) as refused:
        store(storage, "invoices/", data, content_type=content_type)

    assert refused.value.code == code
    assert _stored_keys(storage) == []


def test_a_file_over_the_shared_cap_is_refused_and_nothing_is_stored(storage):
    with pytest.raises(UploadTooLarge):
        store(storage, "invoices/", PDF + b"0" * (MAX_UPLOAD_BYTES - len(PDF) + 1))

    assert _stored_keys(storage) == []


def test_a_file_exactly_at_the_cap_is_stored(storage):
    assert store(storage, "invoices/", PDF + b"0" * (MAX_UPLOAD_BYTES - len(PDF))).size == MAX_UPLOAD_BYTES


def test_only_the_invoice_and_bill_prefixes_are_writable(storage):
    with pytest.raises(ProviderError):
        store(storage, "proofs/", PDF)
    assert _stored_keys(storage) == []


def test_a_read_link_is_signed_and_lasts_at_most_five_minutes(provider_harness):
    storage = provider_harness.storage
    stored = store(storage, "invoices/", PDF)

    url = read_link(storage, stored.key)

    assert provider_harness.fetch(url) == (200, PDF)
    assert PRIVATE_LINK_SECONDS == 300
    from test_storage_contract import link_lifetime

    assert 295 <= link_lifetime(url) <= 300


@pytest.mark.parametrize("key", ["invoices/hotel.pdf", "proofs/9b1e4c2a7d3f48e6a0b5c1d2e3f40516/a.pdf", "invoices/../x"])
def test_a_read_link_is_only_for_invoice_and_bill_keys(storage, key):
    with pytest.raises(ProviderError):
        read_link(storage, key)


def test_nothing_in_the_log_names_a_key_or_a_file(storage):
    with logs.capture() as lines:
        stored = store(storage, "invoices/", PDF, name="Secret Hotel.pdf")
        read_link(storage, stored.key)
        with pytest.raises(PrivateUploadRefused):
            store(storage, "invoices/", PDF, content_type="text/html", name="Secret Hotel.pdf")

    text = json.dumps(lines)
    assert stored.key.split("/")[1] not in text and "Secret" not in text


def _stored_keys(storage):
    """Every file in the private bucket (fake: the files under its directory; S3: a listing)."""
    if hasattr(storage, "root"):
        return [str(p) for p in (storage.root / "private").rglob("*") if p.is_file()]
    listed = storage._s3.list_objects_v2(Bucket=storage._name("private", "x")).get("Contents", [])
    return [o["Key"] for o in listed]
