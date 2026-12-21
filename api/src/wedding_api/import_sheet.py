"""The sheet reader (Spec 2.3): bytes and a declared kind in, sheets of plain strings out.

    read_workbook(data, "xlsx") -> Workbook(sheets=[Sheet(name, hidden, headings, rows, row_numbers, problem)])
    read_sheet(data, kind)      -> the first usable Sheet

It reads cell values only, never evaluates anything, keeps nothing (the bytes live in memory for the
call) and raises `SheetRefused(reason)` for a file it won't read. Kinds: `csv` (UTF-8 with or without
a BOM, comma or semicolon separated, one unnamed sheet), `xlsx` (openpyxl, read-only, `data_only` so
a formula gives its cached value or blank, never a calculation; Excel dates become ISO text; hidden
sheets are listed and marked), and `xlsm` / `xls`, which are only ever refused.

Refusals of the whole file: over 4 MB (ADR-033); `.xlsm` or a workbook carrying macros; `.xls`; a password-
protected or encrypted file (an OLE/CFB container where a zip should be, or an encrypted zip member);
a zip that would expand past 50 MB (checked from the zip directory before anything is opened); bytes
that aren't a workbook. Limits per sheet: 5,000 data rows and 60 columns, a sheet over them (or with
no rows) carries a `problem` and is refused only if it is chosen; the file is refused when no sheet is
usable. Rows are padded or trimmed to the headings' width, entirely blank rows are dropped, and
`row_numbers` keeps each row's number in the sheet (the heading row is 1) so errors can name it.
"""

from __future__ import annotations

import csv
import datetime
import io
import zipfile
from dataclasses import dataclass, field

from .uploads import MAX_UPLOAD_BYTES

MAX_BYTES = MAX_UPLOAD_BYTES  # the one upload cap (ADR-033)
MAX_ROWS = 5000
MAX_COLUMNS = 60
MAX_UNCOMPRESSED = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
MAX_SCANNED_ROWS = 100_000  # blank formatted rows an Excel sheet can carry far past its data
KINDS = ("csv", "xlsx", "xlsm", "xls")
_CFB = bytes.fromhex("D0CF11E0A1B11AE1")  # OLE compound file: an old .xls, or a password-protected .xlsx
_ZIP = b"PK\x03\x04"


class SheetRefused(Exception):
    """A file that can't be read, with a fixed reason code (never a cell value)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Sheet:
    name: str
    headings: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    row_numbers: list[int] = field(default_factory=list)
    hidden: bool = False
    problem: str | None = None  # why this sheet alone can't be imported


@dataclass
class Workbook:
    sheets: list[Sheet]


def sniff_kind(data: bytes, filename: str | None) -> str:
    """The kind from the file name's extension, else from the first bytes; unknown means csv."""
    name = (filename or "").lower()
    for ext in KINDS:
        if name.endswith("." + ext):
            return ext
    if data.startswith(_ZIP):
        return "xlsx"
    if data.startswith(_CFB):
        return "xls"
    return "csv"


def read_workbook(data: bytes, kind: str) -> Workbook:
    if kind not in KINDS:
        raise SheetRefused("unsupported_kind")
    if len(data) > MAX_BYTES:
        raise SheetRefused("file_too_large")
    if kind == "xlsm":
        raise SheetRefused("macro_enabled")
    if kind == "xls":
        raise SheetRefused("old_excel_format")
    sheets = [_read_csv(data)] if kind == "csv" else _read_xlsx(data)
    usable = [s for s in sheets if not s.problem]
    if not usable:
        raise SheetRefused(sheets[0].problem or "no_rows")
    return Workbook(sheets)


def read_sheet(data: bytes, kind: str) -> Sheet:
    """The first usable sheet of the file."""
    return next(s for s in read_workbook(data, kind).sheets if not s.problem)


# --- CSV ---------------------------------------------------------------------------------------


def _read_csv(data: bytes) -> Sheet:
    if data.startswith((_ZIP, _CFB)):
        raise SheetRefused("not_a_sheet")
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
    return _sheet("", enumerate(records, start=1), hidden=False, width=None)


def _sheet(name: str, records, hidden: bool, width: int | None) -> Sheet:
    """Headings and rows from an iterable of (row number, cells); the first row with content is the heading row."""
    sheet = Sheet(name=name, hidden=hidden)
    headings: list[str] | None = None
    scanned = 0
    for number, record in records:
        scanned += 1
        cells = [str(c).strip() for c in record]
        if headings is None:
            if not any(cells):
                continue
            while width is not None and cells and not cells[-1]:
                cells.pop()  # Excel reports a sheet's full width: trailing blank headings aren't columns
            headings = cells
            if len(headings) > MAX_COLUMNS:
                sheet.problem = "too_many_columns"
                return sheet
            sheet.headings = headings
            continue
        cells = cells[: len(headings)]
        if not any(cells):
            if scanned > MAX_SCANNED_ROWS:
                break
            continue
        sheet.rows.append(cells + [""] * (len(headings) - len(cells)))
        sheet.row_numbers.append(number)
        if len(sheet.rows) > MAX_ROWS:
            sheet.problem = "too_many_rows"
            sheet.rows, sheet.row_numbers = [], []
            return sheet
    if headings is None or not sheet.rows:
        sheet.problem = "no_rows"
    return sheet


# --- Excel -------------------------------------------------------------------------------------


def _check_zip(data: bytes) -> None:
    if data.startswith(_CFB):
        raise SheetRefused("password_protected")
    if not data.startswith(_ZIP):
        raise SheetRefused("not_a_sheet")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = archive.infolist()
    except (zipfile.BadZipFile, OSError, ValueError):
        raise SheetRefused("not_a_sheet") from None
    if len(infos) > MAX_ZIP_ENTRIES:
        raise SheetRefused("file_expands_too_much")
    if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
        raise SheetRefused("file_expands_too_much")
    if any(i.flag_bits & 0x1 for i in infos):
        raise SheetRefused("password_protected")
    names = {i.filename.lower() for i in infos}
    if "xl/vbaproject.bin" in names or any(n.startswith("xl/macrosheets/") for n in names):
        raise SheetRefused("macro_enabled")
    if "xl/workbook.xml" not in names:
        raise SheetRefused("not_a_sheet")


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime.datetime):
        return value.date().isoformat() if value.time() == datetime.time(0) else value.isoformat(timespec="seconds")
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))  # a phone number typed as a number keeps its digits, not "9845012345.0"
    return str(value)


def _read_xlsx(data: bytes) -> list[Sheet]:
    _check_zip(data)
    import openpyxl  # imported here: a CSV-only call never loads it

    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # openpyxl raises many types for damaged files; none carries anything to keep
        raise SheetRefused("not_a_sheet") from None
    try:
        sheets = []
        for ws in book.worksheets:
            try:
                records = ((n, [_cell(v) for v in row]) for n, row in enumerate(ws.iter_rows(values_only=True), start=1))
                sheets.append(_sheet(ws.title, records, hidden=ws.sheet_state != "visible", width=0))
            except SheetRefused:
                raise
            except Exception:
                sheets.append(Sheet(name=ws.title, hidden=ws.sheet_state != "visible", problem="not_a_sheet"))
    finally:
        book.close()
    if not sheets:
        raise SheetRefused("no_rows")
    return sheets
