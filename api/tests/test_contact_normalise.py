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


def test_a_postal_address_is_trimmed_with_a_six_digit_pin():
    assert normalise_postal("  12 Invented Lane,\n  Nowhere   Nagar ", " Bengaluru ", "560 001") == {
        "address_lines": "12 Invented Lane,\nNowhere Nagar",
        "city": "Bengaluru",
        "pin": "560001",
    }


@pytest.mark.parametrize(
    ("lines", "city", "pin", "fields"),
    [
        ("", "Bengaluru", "560001", {"address_lines": "required"}),
        ("12 Lane", " ", "560001", {"city": "required"}),
        ("12 Lane", "Bengaluru", "56001", {"pin": "invalid_pin"}),
        ("12 Lane", "Bengaluru", "060001", {"pin": "invalid_pin"}),  # a PIN never starts with 0
        ("12 Lane", "Bengaluru", "56000A", {"pin": "invalid_pin"}),
        ("12 Lane", "Bengaluru", None, {"pin": "invalid_pin"}),
        ("x" * 301, "c" * 101, "1", {"address_lines": "too_long", "city": "too_long", "pin": "invalid_pin"}),
        (None, None, None, {"address_lines": "required", "city": "required", "pin": "invalid_pin"}),
    ],
)
def test_a_postal_address_is_refused_field_by_field(lines, city, pin, fields):
    with pytest.raises(InvalidContact) as refused:
        normalise_postal(lines, city, pin)
    assert refused.value.fields == fields
