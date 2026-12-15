from decimal import Decimal

import pytest

from padpp.values.numbers import parse_amount, to_ascii_digits


@pytest.mark.parametrize(
    "text,want",
    [
        ("₹12,34,567.00", "1234567.00"),
        ("Rs. 45,75,000/-", "4575000"),
        ("Rs.1,905.60", "1905.60"),
        ("-250.00", "-250.00"),
        ("1,234,567", "1234567"),
        ("௧௨௩", "123"),
        ("१२३", "123"),
        ("N/A", None),
        ("", None),
        # The formats the fake documents print.
        ("Rs. 1,61,140/-", "161140"),
        ("Rs. 0/-", "0"),
        ("Rs. 1,113/-", "1113"),
        ("  ₹ 1,905.60  ", "1905.60"),
        ("INR 2,500", "2500"),
        ("rs 99", "99"),
        ("-₹250.00", "-250.00"),
        ("\u2212250.00", "-250.00"),  # the minus sign PDFs print
        ("\u2212₹ 1,905.60", "-1905.60"),
        ("₹\u2212250", "-250"),
        ("\u2212-250", None),
        ("₹ -250.00", "-250.00"),
        ("₹१२,३४,५६७.००", "1234567.00"),
        # Things that are not one amount must not be guessed at.
        ("12,34,56,7", None),
        ("1,,000", None),
        ("1,5", None),
        ("12 34", None),
        ("Rs.", None),
        ("₹", None),
        ("Rs. 100 to 200", None),
        ("12abc", None),
        ("1.2.3", None),
        # Commas only where an Indian or a Western reader would put them.
        ("1,23,45,678", "12345678"),
        ("12,34,567.89", "1234567.89"),
        ("1,234,567.89", "1234567.89"),
        ("12,345", "12345"),
        ("999", "999"),
        ("1234,56", None),
        ("1,23", None),
        ("12,34", None),
        ("1,234,56,789", None),
        ("123,45,678", None),
        ("1,23,456,789", None),
        ("12,3456", None),
        (",123", None),
        ("123,", None),
    ],
)
def test_parse_amount(text, want):
    assert parse_amount(text) == (Decimal(want) if want is not None else None)


def test_parse_amount_keeps_the_paise_exactly():
    # A float would turn 0.1 + 0.2 into 0.30000000000000004. Money must not.
    assert str(parse_amount("Rs. 1,905.60")) == "1905.60"


def test_digits_from_any_script_become_0_to_9():
    assert to_ascii_digits("௧௨௩ ౪౫ ೬೭ ৮৯ ०") == "123 45 67 89 0"
    assert to_ascii_digits("Rs. ١٢٣") == "Rs. 123"


def test_text_that_is_not_a_digit_is_left_alone():
    # ² and ½ are numbers but not decimal digits. They must not turn into 2 or 1.
    assert to_ascii_digits("m² ½ abc ₹") == "m² ½ abc ₹"
