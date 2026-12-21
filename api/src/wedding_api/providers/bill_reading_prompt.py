"""The fixed Bill Reading prompt, the answer's JSON schema and the strict parser (Spec 7.2, #256).

The model receives only the bill's files and `PROMPT` (ADR-025); it answers by calling the one
forced tool, `record_bill`, whose input must match `TOOL_SCHEMA`. Amounts come back in rupees and
become paise here. `parse_answer` is strict: an answer that isn't a reading raises `BillUnreadable`,
so a confused model never produces a half-filled draft that looks sure. The fake Bill Reader's
seed answers go through the same parser, so the fake and Bedrock map answers identically.

Changing the prompt or the schema changes what every bill is asked: review it like code, keep it
free of wedding data (a test checks), and note the change on the Bill Reading developer page.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from . import BILL_FIELDS, CONFIDENCES, EXPENSE_CATEGORIES, BillLineItem, BillReading, BillUnreadable

TOOL_NAME = "record_bill"
MAX_TEXT = 500  # longest text field kept; a longer one means the model is not reading a field
MAX_LINE_ITEMS = 300

PROMPT = """You are reading one vendor bill (an invoice, hotel folio, cab bill or receipt) from India. \
The attached files are its pages, in order. Record what the bill itself prints by calling the \
record_bill tool once.

Rules:
- Copy values exactly as printed. Never guess, infer or calculate a value that is not printed; use null instead.
- Amounts are in Indian rupees as plain numbers with at most two decimals (21280.50, not "Rs 21,280.50").
- base is the amount before extras and tax; extras are additional charges (extra beds, tolls, parking, \
service charges); tax is the total GST or other tax; total is the grand total payable.
- Dates are YYYY-MM-DD.
- gstin is the vendor's 15-character GSTIN.
- line_items lists each printed charge line with any dates, room numbers or vehicle registration numbers \
printed on that line.
- suggested_category is what the bill is for: catering, accommodation, transport, decor, venue, printing or other.
- confidence gives "sure" or "unsure" for every field. Say "unsure" when the print is unclear, cut off, \
handwritten or you are not certain the value is right.
- If the files are not a bill, or nothing on them can be read, set readable to false and every other field to null.
"""

_AMOUNT = {"type": ["number", "null"], "minimum": 0}
_TEXT = {"type": ["string", "null"], "maxLength": MAX_TEXT}
_DATE = {"type": ["string", "null"], "pattern": r"^\d{4}-\d{2}-\d{2}$"}

TOOL_SCHEMA = {
    "type": "object",
    "properties": {
        "readable": {"type": "boolean"},
        "vendor_name": _TEXT,
        "invoice_number": _TEXT,
        "invoice_date": _DATE,
        "gstin": _TEXT,
        "base": _AMOUNT,
        "extras": _AMOUNT,
        "tax": _AMOUNT,
        "total": _AMOUNT,
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": _TEXT,
                    "quantity": {"type": ["number", "null"]},
                    "rate": {"type": ["number", "null"]},
                    "amount": {"type": ["number", "null"]},
                    "dates": {"type": "array", "items": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}},
                    "room_numbers": {"type": "array", "items": {"type": "string"}},
                    "vehicle_numbers": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["description", "quantity", "rate", "amount"],
            },
        },
        "suggested_category": {"type": ["string", "null"], "enum": [*EXPENSE_CATEGORIES, None]},
        "confidence": {
            "type": "object",
            "properties": {name: {"type": "string", "enum": list(CONFIDENCES)} for name in BILL_FIELDS},
        },
    },
    "required": ["readable", "line_items", "confidence"],
}


def _malformed(kind: str = "malformed_answer") -> BillUnreadable:
    return BillUnreadable(kind)


def _text(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > MAX_TEXT:
        raise _malformed()
    return value.strip() or None


def _number(value) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _malformed()
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise _malformed() from None


def _paise(value, *, signed: bool = False) -> int | None:
    rupees = _number(value)
    if rupees is None:
        return None
    paise = rupees * 100
    if paise != paise.to_integral_value() or (paise < 0 and not signed) or not paise.is_finite():
        raise _malformed()
    return int(paise)


def _date(value) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) != 10:
        raise _malformed()
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise _malformed() from None


def _strings(value) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise _malformed()
    return tuple(text for item in value if (text := _text(item)))


def _line_item(item) -> BillLineItem:
    if not isinstance(item, dict):
        raise _malformed()
    dates = item.get("dates") or []
    if not isinstance(dates, list):
        raise _malformed()
    return BillLineItem(
        description=_text(item.get("description")),
        quantity=_number(item.get("quantity")),
        rate=_paise(item.get("rate"), signed=True),
        amount=_paise(item.get("amount"), signed=True),  # a discount line may be negative
        dates=tuple(_date(d) for d in dates),
        room_numbers=_strings(item.get("room_numbers")),
        vehicle_numbers=_strings(item.get("vehicle_numbers")),
    )


def parse_answer(answer, *, input_tokens: int, output_tokens: int, pages: int) -> BillReading:
    """The tool's input as a `BillReading`, or `BillUnreadable`."""
    if not isinstance(answer, dict) or answer.get("readable") is not True:
        raise _malformed("not_a_bill" if isinstance(answer, dict) and answer.get("readable") is False else "malformed_answer")
    items = answer.get("line_items")
    if not isinstance(items, list) or len(items) > MAX_LINE_ITEMS:
        raise _malformed()
    confidence = answer.get("confidence")
    if not isinstance(confidence, dict) or any(value not in CONFIDENCES for value in confidence.values()):
        raise _malformed()
    category = answer.get("suggested_category")
    if category is not None and category not in EXPENSE_CATEGORIES:
        raise _malformed()
    values = {
        "vendor_name": _text(answer.get("vendor_name")),
        "invoice_number": _text(answer.get("invoice_number")),
        "invoice_date": _date(answer.get("invoice_date")),
        "gstin": _text(answer.get("gstin")),
        "base": _paise(answer.get("base")),
        "extras": _paise(answer.get("extras")),
        "tax": _paise(answer.get("tax")),
        "total": _paise(answer.get("total")),
        "line_items": tuple(_line_item(item) for item in items),
        "suggested_category": category,
    }
    # A field with no value is never "sure", whatever the model said.
    sure = {
        name: "sure" if confidence.get(name) == "sure" and values[name] not in (None, ()) else "unsure"
        for name in BILL_FIELDS
    }
    return BillReading(
        **values,
        confidence=sure,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        pages=pages,
        raw=answer,
    )
