"""Amounts as printed in India: ₹12,34,567.00, Rs. 45,75,000/-, in any script's digits."""

import re
import unicodedata
from decimal import Decimal

# The marks that can come before an amount. − (U+2212) is the minus sign PDFs print. They are money marks, not words of a language.
_AMOUNT = re.compile(
    r"""
    (?P<sign1>[-−])?\s*
    (?:₹|rs\.?|inr)?\s*
    (?P<sign2>[-−])?\s*
    (?P<number>
        (?:
            \d+                          # 1234, no commas
            | \d{1,2}(?:,\d{2})*,\d{3}   # Indian: 12,34,567
            | \d{1,3}(?:,\d{3})+        # Western: 1,234,567
        )(?:\.\d+)?                     # and paise
        |\.\d+
    )
    \s*(?:/-|/=)?                    # the "/-" that closes an amount on Indian documents
    """,
    re.IGNORECASE | re.VERBOSE,
)


def to_ascii_digits(text: str) -> str:
    """Turns every decimal digit of any script (௧ १ ٣ ...) into 0-9. Other characters stay."""
    return "".join(
        str(unicodedata.decimal(char)) if unicodedata.category(char) == "Nd" else char
        for char in text
    )


def parse_amount(text: str) -> Decimal | None:
    """The amount in the text, or None if it isn't exactly one amount."""
    match = _AMOUNT.fullmatch(to_ascii_digits(text).strip())
    if match is None:
        return None
    if match["sign1"] and match["sign2"]:
        return None
    amount = Decimal(match["number"].replace(",", ""))
    return -amount if match["sign1"] or match["sign2"] else amount
