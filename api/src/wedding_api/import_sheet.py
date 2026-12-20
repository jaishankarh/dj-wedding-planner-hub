"""The sheet reader (Spec 2.3): bytes and a declared kind in, headings and rows of plain strings out.

    read_sheet(data, "csv") -> Sheet(names=[...], headings=[...], rows=[[...], ...])

It reads cell values only, never evaluates anything, keeps nothing (the bytes live in memory for the
call) and raises `SheetRefused(reason)` for a file it won't read. CSV is UTF-8 with or without a BOM,
comma or semicolon separated. Excel (`xlsx`) arrives in a later ticket: this is the one place it
slots in. Limits: 5 MB, 5,000 data rows, 60 columns. Rows are padded or trimmed to the headings'
width; entirely blank rows are dropped, and `Sheet.row_numbers` keeps each row's number in the sheet
(the heading row is 1) so errors can name it.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 60
KINDS = ("csv", "xlsx")


class SheetRefused(Exception):
    """A file that can't be read, with a fixed reason code (never a cell value)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Sheet:
    names: list[str]
    headings: list[str]
    rows: list[list[str]]
    row_numbers: list[int] = field(default_factory=list)


def read_sheet(data: bytes, kind: str) -> Sheet:
    if kind not in ("csv",):
        raise SheetRefused("unsupported_kind")
    if len(data) > MAX_BYTES:
        raise SheetRefused("file_too_large")
    return _read_csv(data)


def _read_csv(data: bytes) -> Sheet:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SheetRefused("not_utf8") from None
    if not text.strip():
        raise SheetRefused("empty_file")
    first_line = text.splitlines()[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    try:
        records = list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error:
        raise SheetRefused("not_a_sheet") from None
    headings = [c.strip() for c in records[0]]
    if len(headings) > MAX_COLUMNS:
        raise SheetRefused("too_many_columns")
    rows, numbers = [], []
    for number, record in enumerate(records[1:], start=2):
        cells = [c.strip() for c in record[: len(headings)]]
        if not any(cells):
            continue
        rows.append(cells + [""] * (len(headings) - len(cells)))
        numbers.append(number)
        if len(rows) > MAX_ROWS:
            raise SheetRefused("too_many_rows")
    return Sheet(names=[""], headings=headings, rows=rows, row_numbers=numbers)
