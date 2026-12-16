"""What the rules read, said to the finder: the personal values to hide wherever they are
printed, and the numbers the safety net should leave alone."""

from datetime import date
from decimal import Decimal

from padpp.models import Field, Kind
from padpp.values.ids import find_ids

# A date or an amount is never longer than this in digits (7,00,000.00 is 9). A longer number in a
# column that reads as amounts is an account, a card or an ID, and stays hidden.
MOST_DIGITS = 9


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
    return frozenset(digits | _table_digits(fields))


def _table_digits(fields: dict[str, Field]) -> set[str]:
    """The digits of the cells of a table's columns that read as dates or amounts, so that the
    safety net does not hide them as unexplained numbers ("Connected On", "Amount Due").

    Only a column with no kind, and only a cell that is no bigger than a date or an amount can
    be, and in which no ID is found: a column of amounts may hold an account number or a card.
    """
    columns, rows = fields.get("columns"), fields.get("rows")
    if columns is None or rows is None or columns.value is None or rows.value is None:
        return set()
    digits = set()
    for number, column in enumerate(columns.value):
        if column.get("kind") or column.get("value_type") not in ("date", "amount"):
            continue
        for row in rows.value:
            cell = row[number] if number < len(row) else None
            if not isinstance(cell, str) or find_ids(cell):
                continue
            only = _digits(cell)
            if only and len(only) <= MOST_DIGITS:
                digits.add(only)
    return digits


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())
