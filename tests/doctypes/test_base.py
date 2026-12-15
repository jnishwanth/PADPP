from datetime import date
from decimal import Decimal

import pytest

from padpp.doctypes.base import FieldSpec, parse_value


@pytest.mark.parametrize(
    ("kind", "raw", "expected"),
    [
        ("amount", "1,905.60", Decimal("1905.60")),
        ("amount", "Rs. 1,113/-", Decimal(1113)),
        ("amount", "-1,020.89", Decimal("-1020.89")),
        ("amount", "—", None),
        ("amount", "Amount", None),
        ("amount", "104 kWh at Rs 5.80", None),
        ("date", "15-11-2026", date(2026, 11, 15)),
        ("date", "15 Nov 2026", date(2026, 11, 15)),
        ("date", "Due Date", None),
        ("date", "31-02-2026", None),
        ("int", "3,192", 3192),
        ("int", "104", 104),
        ("int", "௧௦௪", 104),
        ("int", "17-06-2026", None),
        ("int", "104.5", None),
        ("int", "", None),
        ("text", "  LT-1 ", "LT-1"),
        ("text", "FLAT   C4,\tROAD", "FLAT C4, ROAD"),
        ("text", "   ", None),
    ],
)
def test_parse_value(kind, raw, expected):
    assert parse_value(kind, raw, "en") == expected


def test_an_unknown_value_type_is_an_error_not_a_guess():
    with pytest.raises(ValueError):
        parse_value("colour", "red", "en")


def test_a_text_field_can_demand_a_shape():
    spec = FieldSpec("consumer_number", "text", shape=r"(?:\D*\d){4}.*")
    assert spec.read("00-287-603-2709", "en") == "00-287-603-2709"
    assert spec.read("Bill No.", "en") is None


def test_a_field_spec_without_a_shape_reads_by_type():
    assert FieldSpec("bill_date", "date").read("15-11-2026", "en") == date(2026, 11, 15)
    assert FieldSpec("bill_date", "date").read("Amount", "en") is None
