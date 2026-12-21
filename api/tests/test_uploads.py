"""The shared upload cap (ADR-033): 4 MB, read with one byte of slack, refused before anything is stored."""

import asyncio
import io

import pytest
from starlette.datastructures import UploadFile
from starlette.requests import Request

from wedding_api.uploads import (
    FORM_OVERHEAD_BYTES, MAX_UPLOAD_BYTES, UploadTooLarge, declared_too_large, read_capped, too_large_response,
)


def file_of(data: bytes) -> UploadFile:
    return UploadFile(io.BytesIO(data), filename="x.png")


def request_with(length) -> Request:
    headers = [] if length is None else [(b"content-length", str(length).encode())]
    return Request({"type": "http", "method": "POST", "headers": headers})


def test_the_cap_is_four_mebibytes():
    assert MAX_UPLOAD_BYTES == 4 * 1024 * 1024


def test_a_file_at_the_cap_is_read_whole_and_one_byte_over_is_refused():
    assert asyncio.run(read_capped(file_of(b"a" * MAX_UPLOAD_BYTES))) == b"a" * MAX_UPLOAD_BYTES
    with pytest.raises(UploadTooLarge):
        asyncio.run(read_capped(file_of(b"a" * (MAX_UPLOAD_BYTES + 1))))


def test_it_reads_at_most_one_byte_past_the_cap():
    class Counting:
        asked = 0

        async def read(self, n):
            Counting.asked = n
            return b"a" * n

    with pytest.raises(UploadTooLarge):
        asyncio.run(read_capped(Counting()))
    assert Counting.asked == MAX_UPLOAD_BYTES + 1


def test_a_smaller_cap_can_be_asked_for_and_an_empty_file_reads_empty():
    assert asyncio.run(read_capped(file_of(b""))) == b""
    with pytest.raises(UploadTooLarge):
        asyncio.run(read_capped(file_of(b"abcd"), cap=3))


@pytest.mark.parametrize(
    "length, over", [(None, False), ("junk", False), (MAX_UPLOAD_BYTES, False), (MAX_UPLOAD_BYTES + FORM_OVERHEAD_BYTES, False), (MAX_UPLOAD_BYTES + FORM_OVERHEAD_BYTES + 1, True)]
)
def test_a_declared_length_far_over_the_cap_is_refused_early(length, over):
    assert declared_too_large(request_with(length)) is over


def test_the_refusal_is_413_with_a_fixed_code_and_nothing_else():
    response = too_large_response()

    assert (response.status_code, response.body) == (413, b'{"error":"file_too_large"}')


def test_the_web_app_mirrors_the_cap_in_one_exported_constant():
    """One number, two places (ADR-033): the screens check it before sending, the API enforces it."""
    import pathlib
    import re

    source = (pathlib.Path(__file__).parents[2] / "web" / "src" / "uploads.ts").read_text()

    assert re.search(r"export const MAX_UPLOAD_BYTES\s*=\s*4\s*\*\s*1024\s*\*\s*1024\b", source)
