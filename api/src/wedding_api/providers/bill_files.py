"""The caps every Bill Reader checks before any call (Spec 7.2, #256): types, magic bytes, files, pages.

`check_bill_files(files)` returns the bill's page count (an image is one page; a PDF's pages are
counted with `pypdf`, so object streams and compressed page trees are counted right) or raises
`BillUnreadable` with a `kind` for logs. Nothing here reads or keeps what the files say.
"""

from __future__ import annotations

import io

from . import BILL_CONTENT_TYPES, MAX_BILL_FILES, MAX_BILL_PAGES, MAX_BILL_PDFS, BillUnreadable

_MAGIC = {
    "application/pdf": lambda data: data.startswith(b"%PDF-"),
    "image/jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    "image/png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/webp": lambda data: data[:4] == b"RIFF" and data[8:12] == b"WEBP",
}


def pdf_pages(data: bytes) -> int:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        return len(PdfReader(io.BytesIO(data), strict=False).pages)
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, OSError):
        raise BillUnreadable("broken_pdf") from None


def check_bill_files(files: list[tuple[str, bytes]]) -> int:
    if not files:
        raise BillUnreadable("no_files")
    if len(files) > MAX_BILL_FILES:
        raise BillUnreadable("too_many_files")
    for content_type, data in files:
        if content_type not in BILL_CONTENT_TYPES:
            raise BillUnreadable("file_type")
        if not data or not _MAGIC[content_type](data):
            raise BillUnreadable("file_content")
    if sum(1 for content_type, _ in files if content_type == "application/pdf") > MAX_BILL_PDFS:
        raise BillUnreadable("too_many_pdfs")
    pages = 0
    for content_type, data in files:
        pages += pdf_pages(data) if content_type == "application/pdf" else 1
        if pages > MAX_BILL_PAGES:
            raise BillUnreadable("too_many_pages")
    if pages == 0:
        raise BillUnreadable("no_pages")
    return pages
