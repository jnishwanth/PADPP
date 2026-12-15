"""The safety net: a long number or a code that no detector explained is hidden anyway.

An ID in a format nobody has seen would otherwise reach an LLM. Dates and bill amounts are
long numbers too, so the caller names the ones it has recognised (`allowed`), by their digits
alone. Whatever it does not name is hidden, even if that hides a harmless number: a wrongly
hidden number costs a field the rules may fill in again, a missed ID costs more.
"""

import re

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank

# Six digits are too many for a bill's own numbers (a reading, a count) and few enough to be an ID.
MIN_DIGITS = 6
MIN_CODE_DIGITS = 4
SCORE = 0.5
_NUMBER = re.compile(r"(?<!\w)\d(?:[\d,.\-/]*\d)?")
_CODE = re.compile(r"(?<![\w\-/])[^\W_][\w\-/]*[^\W_]")

RANK = Rank.LEFTOVER


def find_leftovers(text: str, covered: bytearray, allowed: frozenset[str]) -> list[Finding]:
    """What is left over: numbers of six digits or more, and codes of letters with four digits
    or more, that are not allowed. `covered` marks the characters already found."""
    found = []
    for match in _NUMBER.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if len(digits) >= MIN_DIGITS and digits not in allowed:
            found.append((Kind.NUMBER, match))
    for match in _CODE.finditer(text):
        word = match.group()
        digits = sum(c.isdigit() for c in word)
        if digits >= MIN_CODE_DIGITS and any(c.isalpha() for c in word):
            found.append((Kind.CODE, match))
    return [
        Finding(kind, match.start(), match.end(), Source.deterministic, SCORE)
        for kind, match in found
        if not all(covered[match.start() : match.end()])
    ]
