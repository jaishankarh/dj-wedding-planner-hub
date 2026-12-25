"""The Vendor sheet as CSV (Spec 6c.1, #325), from `headcounts.vendor_sheet`. One row per Item.

Every text cell that a spreadsheet would read as a formula (it starts with `=`, `+`, `-`, `@`, a tab or
a return) is given a leading `'`, so a name typed by staff stays text when the Vendor opens the file.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime

from .households import DIETS, FOOD_NEEDS, WEDDING_TZ

NOT_FINAL = "not final yet"
_LABELS = {"non_veg": "Non-veg"}  # otherwise the value with spaces, capitalised
# (column, part of the split, key in that part)
COUNTS = (
    *(
        (_LABELS.get(key, key.replace("_", " ").capitalize()), part, key)
        for part, keys in (("by_diet", DIETS), ("by_food_need", FOOD_NEEDS))
        for key in keys
    ),
    ("Adult plates", "plates", "adult"), ("Child plates", "plates", "child"), ("Infants (no plate)", "plates", "infant"),
)
HEADER = ("Vendor", "Ceremony", "Date", "Item", "Number", "Finalized at (IST)", *(name for name, _, _ in COUNTS))


def _safe(value):
    return f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _when(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(WEDDING_TZ).strftime("%Y-%m-%d %H:%M")


def render(sheet: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADER)
    ceremony = sheet["ceremony"]
    for item in sheet["items"]:
        split = item["split"] or {}
        writer.writerow([_safe(cell) for cell in (
            sheet["vendor"]["name"], ceremony["name"], ceremony["date"] or "", item["name"],
            item["number"] if item["finalized"] else NOT_FINAL,
            _when(item["finalized_at"]) if item["finalized"] else "",
            *((split.get(part) or {}).get(key, "") for _, part, key in COUNTS),
        )])
    return "\ufeff" + out.getvalue()  # the mark makes Excel read it as UTF-8
