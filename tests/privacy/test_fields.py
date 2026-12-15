"""What the pipeline tells the finder about the fields the rules read."""

from datetime import date
from decimal import Decimal

from padpp.models import Field, Kind, Source
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.fields import allowed_of, kinds_of, known_of
from padpp.privacy.finder import PiiFinder


def field(value, kind=None):
    return Field(value, 0.9, Source.deterministic, kind)


def finder():
    return PiiFinder([IdShapes()], required=["id_shapes"])


def test_known_holds_only_the_personal_fields_that_have_a_value():
    fields = {
        "name": field("Murugan Selvaraj", Kind.PERSON),
        "units": field(104),
        "missing": field(None, Kind.ADDRESS),
        "sale": field(Decimal("1234567.00"), Kind.AMOUNT),
    }
    assert known_of(fields) == [(Kind.PERSON, "Murugan Selvaraj"), (Kind.AMOUNT, "1234567.00")]
    assert kinds_of(fields) == {Kind.PERSON, Kind.AMOUNT}


def test_the_digits_of_a_plain_amount_and_date_are_allowed():
    fields = {"total": field(Decimal("1905.60")), "due": field(date(2026, 11, 15))}
    assert {"190560", "15112026"} <= allowed_of(fields)


def test_a_personal_amount_printed_another_way_is_still_hidden():
    # The sale price is private. The known layer matches "1234567.00" as printed, so the
    # Indian grouping "12,34,567" is left to the safety net, and the net must not be told it is
    # a number to let through.
    fields = {"sale": field(Decimal("1234567.00"), Kind.AMOUNT)}
    text = "Sale price Rs. 1234567.00 (Rs. 12,34,567/-) paid in full."
    found = finder().find(text, known=known_of(fields), allowed=allowed_of(fields))
    hidden = [text[f.start : f.end] for f in found]
    assert "1234567.00" in hidden
    assert any("12,34,567" in piece for piece in hidden)


def test_a_personal_date_is_not_allowed_either():
    fields = {"born": field(date(1990, 4, 5), Kind.NUMBER)}
    assert allowed_of(fields) == frozenset()
