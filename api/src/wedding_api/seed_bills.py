"""Invented seed bills (Spec 7.2, #256): the files the fake Bill Reader knows by their SHA-256.

Built in code, byte for byte the same every time, so their hashes never change and no binary
file sits in the repo. Everything on them is invented and safe for staging (ADR-020); the hotel
folio prints the Known Seed Guest's name on purpose, so the log-scrubbing tests can prove a name
read from a bill never reaches a log line.

- `hotel-folio.pdf`: a one-page PDF folio for two rooms over two nights.
- `cab-bill.png`: a small PNG standing in for a photographed cab bill.
- `unreadable-photo.png`: a blurred, empty photo; the fake raises `BillUnreadable` for it.

`SEED_BILLS` maps each name to `(content_type, bytes)`; `sha256(data)` is the key the fake uses.
"""

from __future__ import annotations

import hashlib
import struct
import zlib

from .seed_data import KNOWN_SEED_GUEST

FOLIO_LINES = (
    "Hotel Invented Residency - Tax Invoice",
    "GSTIN 29AAACI1234F1Z5    Invoice HIR-0042    Date 2027-02-14",
    f"Guest: {KNOWN_SEED_GUEST['name']} (and party)",
    "Room 204  2 nights  13-14 Feb 2027  @ 4,500.00  =  9,000.00",
    "Room 205  2 nights  13-14 Feb 2027  @ 4,500.00  =  9,000.00",
    "Extra mattress  Room 205  2 nights  @ 500.00  =  1,000.00",
    "Base 18,000.00   Extras 1,000.00   GST 12% 2,280.00",
    "Total 21,280.00",
)


def _pdf(lines: tuple[str, ...]) -> bytes:
    """A minimal valid one-page PDF showing `lines` in Helvetica (offsets computed, no dates)."""
    text = "\n".join(
        f"BT /F1 11 Tf 40 {780 - 18 * i} Td ({line.replace('(', '[').replace(')', ']')}) Tj ET"
        for i, line in enumerate(lines)
    ).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(text) + text + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _png(width: int, height: int, pixel) -> bytes:
    """A greyscale PNG; `pixel(x, y)` gives each byte."""
    rows = b"".join(b"\x00" + bytes(pixel(x, y) for x in range(width)) for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")


def _cab_bill_pixel(x: int, y: int) -> int:
    # Paper with ruled lines and a darker "total" box, like a photographed cab slip.
    if 90 <= y <= 110 and 120 <= x <= 230:
        return 60
    return 200 if y % 16 == 0 else 245


def _blur_pixel(x: int, y: int) -> int:
    return 120 + (x * 7 + y * 3) % 9


SEED_BILLS: dict[str, tuple[str, bytes]] = {
    "hotel-folio.pdf": ("application/pdf", _pdf(FOLIO_LINES)),
    "cab-bill.png": ("image/png", _png(240, 160, _cab_bill_pixel)),
    "unreadable-photo.png": ("image/png", _png(64, 64, _blur_pixel)),
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
