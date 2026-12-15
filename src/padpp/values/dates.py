"""Dates as printed in India. Day comes first: 01/10/2026 is the first of October."""

import re
from datetime import date

from padpp.languages import get_language
from padpp.values.numbers import to_ascii_digits

# A run of digits, or a run of anything else that is not a separator.
_TOKENS = re.compile(r"\d+|[^\d\s,/.\-]+")
_TWO_DIGIT_YEAR_SPLIT = 69  # 00-68 are 2000s and 69-99 are 1900s, as in Python's strptime


def parse_date(text: str, language: str = "en") -> date | None:
    """The date in the text, or None if it isn't exactly one real date."""
    lang = get_language(language)
    numbers: list[str] = []
    month: int | None = None
    shape = ""  # N for a number, M for a month name, in the order they appear
    for token in _TOKENS.findall(to_ascii_digits(text).casefold()):
        if token.isdecimal():
            numbers.append(token)
            shape += "N"
        elif token in lang.months:
            month = lang.months[token]
            shape += "M"
        elif token in lang.date_words:
            continue
        elif token in lang.ordinal_suffixes and shape.endswith("N"):
            continue  # the "th" of 14th
        else:
            return None
    if shape == "NNN":
        if len(numbers[0]) == 4:  # 2026-10-01
            year, month_text, day = numbers
        else:  # 15-11-2026
            day, month_text, year = numbers
        return _make(day, int(month_text) if len(month_text) <= 2 else 0, year)
    if shape in ("NMN", "MNN") and month is not None:
        # 14 Oct 2026, or October 14, 2026
        day, year = numbers
        return _make(day, month, year)
    return None


def _make(day: str, month: int, year: str) -> date | None:
    if len(year) not in (2, 4) or len(day) > 2:
        return None
    year_number = int(year)
    if len(year) == 2:
        year_number += 2000 if year_number < _TWO_DIGIT_YEAR_SPLIT else 1900
    try:
        return date(year_number, month, int(day))
    except ValueError:
        return None
