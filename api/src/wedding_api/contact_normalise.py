"""Contact normalisation (Spec 2.1, #136): pure functions, one stored spelling per Contact.

    normalise_phone(raw)                      -> "+919845012345" (E.164)
    normalise_email(raw)                      -> "ravi@example.com"
    normalise_postal(address_lines, city, postal_code, country="IN")
                                              -> {"address_lines", "city", "postal_code", "country"}

Each raises `InvalidContact({field: code})` for a value it can't accept, never carrying the value
(so a refusal can be returned or logged without leaking it). The Households module, Bulk Import
(Spec 2.3) and the Card QR (Spec 5.1) all call these, so the same number or address is one Contact
however it was typed.

Phones: separators (spaces, dashes, dots, brackets) are ignored. Ten digits, or eleven with a
leading 0, or twelve starting 91, are Indian and become `+91…`; `00` is read as `+`. Anything else
must carry a `+` country code and have 8 to 15 digits in all; `+91` needs exactly ten more digits,
not starting with 0.

Postal addresses: the country is an ISO 3166-1 alpha-2 code (`IN` when not given). In India the
postal code is a 6-digit PIN (`invalid_pin`); elsewhere it is optional and free-form, up to 12
letters, digits, spaces or dashes, upper-cased (`invalid_postal_code`).
"""

from __future__ import annotations

import re

EMAIL_MAX = 254
ADDRESS_MAX = 300
CITY_MAX = 100

_SEPARATORS = re.compile(r"[\s\-().]")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")
_PIN = re.compile(r"^[1-9][0-9]{5}$")
_POSTAL_CODE = re.compile(r"^[A-Z0-9][A-Z0-9 \-]{0,11}$")
POSTAL_CODE_MAX = 12
DEFAULT_COUNTRY = "IN"

# ISO 3166-1 alpha-2: every officially assigned code. The web form's list (web/src/countries.ts) matches.
COUNTRIES = frozenset(
    """
    AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS
    BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE
    EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM
    HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC
    LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA
    NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW
    SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO
    TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW
    """.split()
)


class InvalidContact(ValueError):
    """One code per bad field, e.g. {"value": "invalid_phone"}. Never carries the value."""

    def __init__(self, fields: dict[str, str]):
        super().__init__("invalid contact")
        self.fields = fields


def normalise_phone(raw) -> str:
    if not isinstance(raw, str):
        raise InvalidContact({"value": "invalid_phone"})
    compact = _SEPARATORS.sub("", raw)
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if compact.startswith("+"):
        digits = compact[1:]
        if not digits.isdigit() or not digits.isascii():
            raise InvalidContact({"value": "invalid_phone"})
        if digits.startswith("91"):
            national = digits[2:]
        elif 8 <= len(digits) <= 15 and digits[0] != "0":
            return "+" + digits
        else:
            raise InvalidContact({"value": "invalid_phone"})
    else:
        if not compact.isdigit() or not compact.isascii():
            raise InvalidContact({"value": "invalid_phone"})
        if len(compact) == 11 and compact.startswith("0"):
            national = compact[1:]
        elif len(compact) == 12 and compact.startswith("91"):
            national = compact[2:]
        else:
            national = compact
    if len(national) != 10 or national[0] == "0":
        raise InvalidContact({"value": "invalid_phone"})
    return "+91" + national


def normalise_email(raw) -> str:
    if not isinstance(raw, str):
        raise InvalidContact({"value": "invalid_email"})
    email = raw.strip().lower()
    if len(email) > EMAIL_MAX or not _EMAIL.match(email):
        raise InvalidContact({"value": "invalid_email"})
    return email


def _text(value, maximum: int, field: str, errors: dict, keep_lines: bool = False) -> str | None:
    if not isinstance(value, str) or not value.strip():
        errors[field] = "required"
        return None
    if keep_lines:
        cleaned = "\n".join(" ".join(line.split()) for line in value.strip().splitlines() if line.strip())
    else:
        cleaned = " ".join(value.split())
    if len(cleaned) > maximum:
        errors[field] = "too_long"
        return None
    return cleaned


def normalise_postal(address_lines, city, postal_code, country=None) -> dict:
    errors: dict[str, str] = {}
    lines = _text(address_lines, ADDRESS_MAX, "address_lines", errors, keep_lines=True)
    town = _text(city, CITY_MAX, "city", errors)
    nation = DEFAULT_COUNTRY if country is None else country.strip().upper() if isinstance(country, str) else ""
    if nation not in COUNTRIES:
        errors["country"] = "invalid_country"
        nation = None
    code = None
    if nation == DEFAULT_COUNTRY:
        code = _SEPARATORS.sub("", postal_code) if isinstance(postal_code, str) else ""
        if not _PIN.match(code) or not code.isascii():
            errors["postal_code"] = "invalid_pin"
    elif nation is not None and postal_code is not None:
        if not isinstance(postal_code, str):
            errors["postal_code"] = "invalid_postal_code"
        else:
            code = " ".join(postal_code.split()).upper() or None
            if code is not None and (not code.isascii() or not _POSTAL_CODE.match(code)):
                errors["postal_code"] = "invalid_postal_code"
    if errors:
        raise InvalidContact(errors)
    return {"address_lines": lines, "city": town, "postal_code": code, "country": nation}
