"""The Bill Reader contract (Spec 7.2, #256): every Bill Reader behaves alike (ADR-012, ADR-025).

`read(files)` takes a bill's files as `(content_type, bytes)` and returns a `BillReading`: the
Vendor, invoice number and date, GSTIN, base, extras, tax and total in paise, line items, a
suggested Expense Category, which fields are unsure, and token counts. A bill it can't read raises
`BillUnreadable`; a reader that can't be reached raises `BillReaderUnavailable` after exactly one
call. Files over the caps (10 files, 30 pages, PDF/JPEG/PNG/WebP only) are refused before any call."""

from datetime import date
from decimal import Decimal

import pytest
from pypdf import PdfWriter

from bill_reader_harness import seed_files
from wedding_api.providers import BillReaderUnavailable, BillUnreadable


def pdf_with_pages(count: int) -> bytes:
    import io

    writer = PdfWriter()
    for _ in range(count):
        writer.add_blank_page(width=595, height=842)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_a_hotel_folio_is_read_into_its_fields(bill_reader):
    reading = bill_reader.reader.read(seed_files("hotel-folio.pdf"))

    assert reading.vendor_name == "Hotel Invented Residency"
    assert reading.invoice_number == "HIR-0042"
    assert reading.invoice_date == date(2027, 2, 14)
    assert reading.gstin == "29AAACI1234F1Z5"
    assert (reading.base, reading.extras, reading.tax, reading.total) == (1_800_000, 100_000, 228_000, 2_128_000)
    assert reading.suggested_category == "accommodation"
    assert reading.pages == 1
    rooms = [item for item in reading.line_items if item.room_numbers]
    assert [item.room_numbers for item in rooms] == [("204",), ("205",), ("205",)]
    assert rooms[0].quantity == Decimal("2")
    assert rooms[0].rate == 450_000 and rooms[0].amount == 900_000
    assert rooms[0].dates == (date(2027, 2, 13), date(2027, 2, 14))


def test_unsure_fields_are_marked(bill_reader):
    reading = bill_reader.reader.read(seed_files("hotel-folio.pdf"))

    assert reading.unsure_fields() == {"gstin"}
    assert reading.confidence["total"] == "sure"


def test_a_cab_bill_carries_its_vehicle_number(bill_reader):
    reading = bill_reader.reader.read(seed_files("cab-bill.png"))

    assert reading.suggested_category == "transport"
    assert reading.line_items[0].vehicle_numbers == ("KA01AB1234",)
    assert "invoice_number" in reading.unsure_fields()  # the stand-in model couldn't read it
    assert reading.invoice_number is None


def test_token_counts_are_reported(bill_reader):
    reading = bill_reader.reader.read(seed_files("cab-bill.png"))

    assert reading.input_tokens > 0 and reading.output_tokens > 0


def test_an_unreadable_photo_raises_bill_unreadable_after_one_call(bill_reader):
    with pytest.raises(BillUnreadable):
        bill_reader.reader.read(seed_files("unreadable-photo.png"))

    assert bill_reader.calls() == 1


def test_an_unavailable_reader_raises_after_exactly_one_call(bill_reader):
    bill_reader.go_down()

    with pytest.raises(BillReaderUnavailable):
        bill_reader.reader.read(seed_files("hotel-folio.pdf"))

    assert bill_reader.calls() == 1


@pytest.mark.parametrize(
    "files",
    [
        pytest.param([], id="no files"),
        pytest.param(seed_files("cab-bill.png") * 11, id="11 files"),
        pytest.param([("application/pdf", pdf_with_pages(31))], id="31 pages"),
        pytest.param([("application/pdf", pdf_with_pages(20)), ("application/pdf", pdf_with_pages(11))], id="31 pages in 2 files"),
        pytest.param([("image/heic", b"\x00\x00\x00\x18ftypheic")], id="HEIC"),
        pytest.param([("application/pdf", seed_files("cab-bill.png")[0][1])], id="a PNG sent as a PDF"),
        pytest.param([("image/jpeg", seed_files("cab-bill.png")[0][1])], id="a PNG sent as a JPEG"),
        pytest.param([("application/pdf", b"%PDF-1.4 not really")], id="a broken PDF"),
        pytest.param([("image/png", b"")], id="an empty file"),
        pytest.param([("application/pdf", pdf_with_pages(1))] * 6, id="6 PDFs (Bedrock takes 5 documents)"),
    ],
)
def test_files_outside_the_caps_are_refused_before_any_call(bill_reader, files):
    with pytest.raises(BillUnreadable):
        bill_reader.reader.read(files)

    assert bill_reader.calls() == 0


def test_thirty_pages_in_ten_files_are_accepted(bill_reader):
    files = seed_files("hotel-folio.pdf") + [("application/pdf", pdf_with_pages(3))] * 4 + seed_files("cab-bill.png") * 5
    # 1 + 12 + 5 = 18 pages; the reading is the first file's (the folio)
    reading = bill_reader.reader.read(files)

    assert reading.pages == 18
    assert bill_reader.calls() == 1
