"""Object storage contract: the same behaviour from the fake and from S3 (under moto)."""

import pytest

from wedding_api.providers import ObjectNotFound, ProviderError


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
