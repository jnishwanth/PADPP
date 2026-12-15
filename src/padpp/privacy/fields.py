"""What the rules read, said to the finder: the personal values to hide wherever they are
printed, and the numbers the safety net should leave alone."""

from datetime import date
from decimal import Decimal

from padpp.models import Field, Kind


def as_text(value: object) -> str:
    return f"{value:.2f}" if isinstance(value, Decimal) else str(value)


def known_of(fields: dict[str, Field]) -> list[tuple[Kind, str]]:
    """The personal values the rules read, so that every other place they are printed is hidden."""
    return [
        (field.kind, as_text(field.value))
        for field in fields.values()
        if field.kind is not None and field.value is not None
    ]


def kinds_of(fields: dict[str, Field]) -> set[Kind]:
    return {kind for kind, _ in known_of(fields)}


def allowed_of(fields: dict[str, Field]) -> frozenset[str]:
    """The digits of the dates and amounts the rules read, so that the safety net does not hide
    them as unexplained numbers.

    Only fields with no kind: a personal amount or date (a sale price, a birth date) is hidden
    wherever it is printed, and the net is how its other spellings ("12,34,567" for
    "1234567.00") are caught. An ID the detectors know is never freed by this either: the net
    only looks at what no detector has found.
    """
    digits = set()
    for field in fields.values():
        if field.kind is not None:
            continue
        value = field.value
        if isinstance(value, Decimal):
            digits |= {_digits(f"{value:.2f}"), _digits(f"{value.normalize():f}")}
        elif isinstance(value, date):
            d, m, y = f"{value.day:02d}", f"{value.month:02d}", f"{value.year:04d}"
            digits |= {d + m + y, y + m + d, m + d + y}
    return frozenset(digits)


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())
