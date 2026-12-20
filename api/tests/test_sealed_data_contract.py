"""Sealed data contract (Spec 0.2, #158): the same behaviour from the fake and from KMS (under moto).

`seal(purpose, context, plaintext)` and `open(purpose, context, sealed)` for the purposes
`id_proofs` and `health_notes`; the context (e.g. the record id) is bound to the sealed bytes.
"""

import pytest

from wedding_api.providers import PURPOSES, ProviderError, SealRefused

NOTE = "Diabetic; carries insulin in a cold bag".encode()


@pytest.mark.parametrize("purpose", ["id_proofs", "health_notes"])
def test_sealed_bytes_open_to_the_same_plaintext(sealed_data, purpose):
    sealed = sealed_data.seal(purpose, {"record": "r-1"}, NOTE)

    assert sealed_data.open(purpose, {"record": "r-1"}, sealed) == NOTE


def test_the_purposes_are_id_proofs_and_health_notes():
    assert PURPOSES == ("id_proofs", "health_notes")


def test_sealed_bytes_never_contain_the_plaintext(sealed_data):
    sealed = sealed_data.seal("health_notes", {"record": "r-1"}, NOTE)

    assert NOTE not in sealed
    assert b"insulin" not in sealed


def test_sealing_the_same_plaintext_twice_gives_different_bytes(sealed_data):
    first = sealed_data.seal("health_notes", {"record": "r-1"}, NOTE)
    second = sealed_data.seal("health_notes", {"record": "r-1"}, NOTE)

    assert first != second


def test_opening_with_the_wrong_purpose_is_refused(sealed_data):
    sealed = sealed_data.seal("health_notes", {"record": "r-1"}, NOTE)

    with pytest.raises(SealRefused):
        sealed_data.open("id_proofs", {"record": "r-1"}, sealed)


@pytest.mark.parametrize("context", [{"record": "r-2"}, {}, {"record": "r-1", "extra": "x"}])
def test_opening_with_another_context_is_refused(sealed_data, context):
    sealed = sealed_data.seal("health_notes", {"record": "r-1"}, NOTE)

    with pytest.raises(SealRefused):
        sealed_data.open("health_notes", context, sealed)


def test_tampered_sealed_bytes_are_refused(sealed_data):
    sealed = bytearray(sealed_data.seal("id_proofs", {"record": "r-1"}, b"masked proof"))
    sealed[-1] ^= 0x01

    with pytest.raises(SealRefused):
        sealed_data.open("id_proofs", {"record": "r-1"}, bytes(sealed))


@pytest.mark.parametrize("garbage", [b"", b"\x00", b"not sealed at all"])
def test_bytes_that_were_never_sealed_are_refused(sealed_data, garbage):
    with pytest.raises(SealRefused):
        sealed_data.open("id_proofs", {"record": "r-1"}, garbage)


def test_an_unknown_purpose_is_refused(sealed_data):
    with pytest.raises(ProviderError):
        sealed_data.seal("bills", {"record": "r-1"}, b"x")


@pytest.mark.parametrize("context", [{"purpose": "id_proofs"}, {"aws:s3:arn": "x"}, {"record": 7}, {"": "x"}])
def test_a_context_must_be_plain_names_and_strings(sealed_data, context):
    with pytest.raises(ProviderError):
        sealed_data.seal("id_proofs", context, b"x")


def test_an_empty_plaintext_round_trips(sealed_data):
    sealed = sealed_data.seal("id_proofs", {"record": "r-1"}, b"")

    assert sealed_data.open("id_proofs", {"record": "r-1"}, sealed) == b""
