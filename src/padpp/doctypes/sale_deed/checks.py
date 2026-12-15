"""Checks that a deed's numbers agree with each other. Each returns issues, never raises."""

from decimal import Decimal

from padpp.models import Field, Issue


def check_deed(fields: dict[str, Field]) -> list[Issue]:
    return _price_in_words(fields)


def _value(fields: dict[str, Field], name: str):
    field = fields.get(name)
    return None if field is None else field.value


def _price_in_words(fields: dict[str, Field]) -> list[Issue]:
    """The price in figures and in words must be the same sum. Either may be missing (a deed need
    not print the words, or a scan may not read them), and then there is nothing to compare."""
    figures, words = _value(fields, "sale_consideration"), _value(fields, "consideration_in_words")
    if figures is None or words is None:
        return []
    if Decimal(str(figures)) != Decimal(str(words)):
        return [Issue("consideration_mismatch", ("sale_consideration", "consideration_in_words"))]
    return []
