"""Contact normalisation (Spec 2.1, #136): pure functions that Bulk Import (Spec 2.3) and the
Card QR (Spec 5.1) reuse. Table-driven: each row is a spelling and what it must become."""

import pytest

from wedding_api.contact_normalise import InvalidContact, normalise_email, normalise_phone, normalise_postal

ONE_NUMBER = "+919845012345"


@pytest.mark.parametrize(
    "typed",
    [
        "9845012345",  # bare 10 digits
        "98450 12345",  # spaces
        "98450-12345",  # dashes
        "09845012345",  # a leading 0
        "+91 98450 12345",  # with the country code
        "91 98450-12345",  # country code without the +
        "(+91) 98450.12345",
        "0091 98450 12345",  # the international prefix
    ],
)
def test_the_same_indian_number_typed_any_way_is_one_e164_value(typed):
    assert normalise_phone(typed) == ONE_NUMBER


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("+44 20 7946 0958", "+442079460958"),
        ("+1 (415) 555-0100", "+14155550100"),
        ("+971 50 123 4567", "+971501234567"),
        ("0044 20 7946 0958", "+442079460958"),
        ("080 2345 6789", "+918023456789"),  # an Indian landline with its STD code
    ],
)
def test_numbers_with_a_country_code_are_kept_with_it(typed, expected):
    assert normalise_phone(typed) == expected


@pytest.mark.parametrize(
    "typed",
    [
        "442079460958",  # a foreign number without its +country code
        "0 98450 1234",  # too short
        "98450123456",  # 11 digits, not a leading 0
        "+91 98450 1234",  # +91 needs exactly 10 more digits
        "+91 0845012345",  # an Indian number never starts with 0 after +91
        "+1234",  # too short for any country
        "+1234567890123456",  # too long (E.164 is at most 15 digits)
        "phone me",
        "98450 12345 ext 2",
        "",
        "   ",
        None,
        12345,
    ],
)
def test_anything_else_is_not_a_phone_number(typed):
    with pytest.raises(InvalidContact) as refused:
        normalise_phone(typed)
    assert refused.value.fields == {"value": "invalid_phone"}
    assert "98450" not in str(refused.value)  # never echoes the value


@pytest.mark.parametrize(
    "typed", ["ravi@example.com", "Ravi@Example.com", "  RAVI@EXAMPLE.COM ", "ravi@EXAMPLE.com\n"]
)
def test_emails_match_whatever_their_capitals_and_spaces(typed):
    assert normalise_email(typed) == "ravi@example.com"


@pytest.mark.parametrize(
    "typed", ["ravi", "ravi@", "@example.com", "ravi@example", "ra vi@example.com", "ravi@@example.com", "a@b.", "", None, "x" * 250 + "@example.com"]
)
def test_anything_else_is_not_an_email_address(typed):
    with pytest.raises(InvalidContact) as refused:
        normalise_email(typed)
    assert refused.value.fields == {"value": "invalid_email"}


def test_a_postal_address_is_trimmed_with_a_six_digit_pin_and_india_by_default():
    assert normalise_postal("  12 Invented Lane,\n  Nowhere   Nagar ", " Bengaluru ", "560 001") == {
        "address_lines": "12 Invented Lane,\nNowhere Nagar",
        "city": "Bengaluru",
        "postal_code": "560001",
        "country": "IN",
    }


@pytest.mark.parametrize(
    ("code", "country", "expected"),
    [
        ("560001", "in", ("560001", "IN")),  # the country is an ISO code, any case
        (" sw1a  1aa ", "GB", ("SW1A 1AA", "GB")),  # spaces collapsed, letters upper-cased
        ("94105-1234", "US", ("94105-1234", "US")),
        ("K1A 0B1", " ca ", ("K1A 0B1", "CA")),
        ("0150", "NO", ("0150", "NO")),  # a leading 0 is fine outside India
        ("", "AE", (None, "AE")),  # some countries have no postal code
        (None, "AE", (None, "AE")),
        ("ABCDEFGHIJKL", "SG", ("ABCDEFGHIJKL", "SG")),  # 12 characters is the most
    ],
)
def test_a_postal_address_abroad_has_its_country_and_a_free_form_postal_code(code, country, expected):
    postal = normalise_postal("1 Invented Street", "Elsewhere", code, country)
    assert (postal["postal_code"], postal["country"]) == expected


@pytest.mark.parametrize(
    ("lines", "city", "code", "country", "fields"),
    [
        ("", "Bengaluru", "560001", "IN", {"address_lines": "required"}),
        ("12 Lane", " ", "560001", "IN", {"city": "required"}),
        ("12 Lane", "Bengaluru", "56001", "IN", {"postal_code": "invalid_pin"}),
        ("12 Lane", "Bengaluru", "060001", "IN", {"postal_code": "invalid_pin"}),  # a PIN never starts with 0
        ("12 Lane", "Bengaluru", "56000A", "IN", {"postal_code": "invalid_pin"}),
        ("12 Lane", "Bengaluru", None, "IN", {"postal_code": "invalid_pin"}),  # India needs its PIN
        ("12 Lane", "Bengaluru", "", None, {"postal_code": "invalid_pin"}),  # no country is India
        ("12 Lane", "London", "ABCDEFGHIJKLM", "GB", {"postal_code": "invalid_postal_code"}),  # 13 characters
        ("12 Lane", "London", "SW1A#1AA", "GB", {"postal_code": "invalid_postal_code"}),
        ("12 Lane", "London", 12345, "GB", {"postal_code": "invalid_postal_code"}),
        ("12 Lane", "London", "SW1A 1AA", "UK", {"country": "invalid_country"}),  # not an ISO code (GB is)
        ("12 Lane", "London", "SW1A 1AA", "GBR", {"country": "invalid_country"}),
        ("12 Lane", "London", "SW1A 1AA", "", {"country": "invalid_country"}),
        ("12 Lane", "London", "SW1A 1AA", 44, {"country": "invalid_country"}),
        ("x" * 301, "c" * 101, "1", "IN", {"address_lines": "too_long", "city": "too_long", "postal_code": "invalid_pin"}),
        (None, None, None, "IN", {"address_lines": "required", "city": "required", "postal_code": "invalid_pin"}),
    ],
)
def test_a_postal_address_is_refused_field_by_field(lines, city, code, country, fields):
    with pytest.raises(InvalidContact) as refused:
        normalise_postal(lines, city, code, country)
    assert refused.value.fields == fields
    assert "SW1A" not in str(refused.value)  # never echoes the value


def test_the_web_forms_country_list_is_the_one_the_api_accepts():
    import re
    from pathlib import Path

    from wedding_api.contact_normalise import COUNTRIES

    source = (Path(__file__).resolve().parents[2] / "web" / "src" / "countries.ts").read_text()
    listed = re.search(r"const CODES = `([^`]*)`", source).group(1).split()
    assert len(COUNTRIES) == 249  # every officially assigned ISO 3166-1 alpha-2 code
    assert sorted(listed) == sorted(COUNTRIES)
