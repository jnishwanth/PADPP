"""Finds Indian ID numbers in text: Aadhaar, PAN, GSTIN, IFSC, phone, email and PIN code.

This is the first, cheapest layer of personal-data detection. Missing an ID is worse than
hiding a harmless number, so a wrong checksum lowers a score but never removes a finding.
"""

import re

from padpp.languages import Language, get_language
from padpp.models import Finding, Kind, Source
from padpp.values.numbers import to_ascii_digits
from padpp.values.separators import plain_separators

# Verhoeff's check digit: d is a multiplication table of the dihedral group of order 10, p is
# a permutation that changes with each position. A number is valid when the running product
# of its digits, read from the right, ends at 0.
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)

# Letters that OCR reads for digits. They count only when an Aadhaar word is just before.
_MISREAD = str.maketrans({"O": "0", "I": "1", "l": "1", "B": "8", "S": "5"})
_LABEL_REACH = 20

# Scores. A checksum that passes proves more than one that fails, but both are reported.
_AADHAAR_VALID, _AADHAAR_BAD = 0.95, 0.6
_AADHAAR_LABEL_BONUS, _AADHAAR_MISREAD_PENALTY, _AADHAAR_BARE_PENALTY = 0.1, 0.1, 0.2
# The fourth letter of a real PAN is one of these. Fakes use D, so it can only change the score.
_REAL_PAN_FOURTH = frozenset("PCHFATBLJG")
# A code in lower case is likelier to be a word or a typo, unless a label such as "PAN" is just before.
_LOWER_CASE_SCORE = 0.5

# Not preceded or followed by a letter, digit or underscore: "L0074471178961193" holds no ID.
# Nor part of a decimal number: "Rs 9876543210.50" is an amount, not a phone.
_START, _END = r"(?<!\w)(?<!\d\.)", r"(?!\w)(?!\.\d)"
_DIGIT_OR_MISREAD = r"[\dOIlBS]"
# OCR spaces the groups of an Aadhaar unevenly. Between any two of its 12 digits, accept up to
# three of: space, line break, hyphen, slash. A tab is not here: it separates spreadsheet cells.
_BREAK = r"[ \r\n\-/]"
_AADHAAR = re.compile(rf"{_START}[2-9BS](?:{_BREAK}{{0,3}}{_DIGIT_OR_MISREAD}){{11}}{_END}")
_BREAKS = re.compile(f"{_BREAK}+")
# Letters are written a-zA-Z, not matched case-blind: that would also take the Kelvin sign for K.
_PAN = re.compile(rf"{_START}[A-Za-z]{{5}}\d{{4}}[A-Za-z]{_END}")
_GSTIN = re.compile(rf"{_START}\d{{2}}[A-Za-z]{{5}}\d{{4}}[A-Za-z][1-9A-Za-z][Zz][0-9A-Za-z]{_END}")
_IFSC = re.compile(rf"{_START}[A-Za-z]{{4}}0[A-Za-z0-9]{{6}}{_END}")
# 10 digits, first 6-9, grouped 5-5, 4-3-3 or 3-3-4 (or not grouped), after an optional +91, 91 or 0.
_PHONE = re.compile(
    rf"{_START}(?P<prefix>(?:\+\s?91|91|0)[ -]?)?[6-9](?:\d{{4}}[ -]?\d{{5}}|\d{{3}}[ -]?\d{{3}}"
    rf"[ -]?\d{{3}}|\d{{2}}[ -]?\d{{3}}[ -]?\d{{4}}){_END}"
)
_EMAIL = re.compile(
    r"(?<![\w.%+-])[\w.%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])"
)
# Six digits, first 1-9. Whether it is a PIN code depends on the words around it.
_PIN = re.compile(rf"{_START}[1-9]\d{{5}}{_END}(?![.,]\d)")
_PLACE_DASH = re.compile(r"[^\W\d_]\s*[-–—]\s*$")  # "Salem - 636455", also across a line break
_ADDRESS_COMMA = re.compile(r"[^\W\d_]\s*,\s*$")  # "..., Coimbatore, 641653"
_ADDRESS_END = re.compile(r"[ \t]*(?:$|[.;)])", re.MULTILINE)  # end of a line or sentence
_CHAIN_LEFT, _CHAIN_RIGHT = re.compile(r"\d[ -]{1,2}$"), re.compile(r"[ -]{1,2}\d")


def verhoeff_valid(digits: str) -> bool:
    """True when the digits, whose last one is the check digit, pass Verhoeff's test."""
    if not digits.isascii() or not digits.isdigit():
        return False
    total = 0
    for position, digit in enumerate(reversed(digits)):
        total = _D[total][_P[position % 8][int(digit)]]
    return total == 0


def find_ids(text: str, language: Language | None = None) -> list[Finding]:
    """Every ID-shaped value in the text, in order. Digits of any script are read as digits."""
    language = language or get_language("en")
    words, states = language.id_words, language.states
    # One character becomes one character, so a position here is a position in the original.
    # Every dash is "-" and an invisible character a "-" too: "4821–7736–1094" is an Aadhaar.
    plain = plain_separators(to_ascii_digits(text), keep_length=True)
    found = [
        *_aadhaar(plain, words.get("aadhaar", frozenset())),
        *_coded(_GSTIN, Kind.GSTIN, plain, words, lambda match: 0.9),
        *_coded(_PAN, Kind.PAN, plain, words, lambda match: _pan_score(match.group())),
        *_coded(_IFSC, Kind.IFSC, plain, words, lambda match: 0.9),
        *_phones(plain),
        *_simple(_EMAIL, Kind.EMAIL, plain, lambda match: 0.95),
        *_pins(plain, words.get("pincode", frozenset()), states),
    ]
    return sorted(found, key=lambda finding: (finding.start, finding.end))


def _finding(kind: Kind, match: re.Match, score: float) -> Finding:
    return Finding(kind, match.start(), match.end(), Source.deterministic, score)


def _simple(pattern: re.Pattern, kind: Kind, text: str, score) -> list[Finding]:
    return [_finding(kind, match, score(match)) for match in pattern.finditer(text)]


def _coded(pattern: re.Pattern, kind: Kind, text: str, words, score) -> list[Finding]:
    """PAN, GSTIN and IFSC: letters and digits in a fixed shape, usually in capitals."""
    label_words = words.get(kind.value.lower(), frozenset())
    found = []
    for match in pattern.finditer(text):
        value = score(match)
        lower = match.group() != match.group().upper()
        if lower and not _words_before(label_words, text, match.start(), _LABEL_REACH):
            value = min(value, _LOWER_CASE_SCORE)
        found.append(_finding(kind, match, value))
    return found


def _pan_score(pan: str) -> float:
    return 0.95 if pan[3].upper() in _REAL_PAN_FOURTH else 0.8


def _words_before(pattern_words: frozenset[str], text: str, end: int, reach: int) -> bool:
    """True if one of the words (any case) sits in the `reach` characters before `end`."""
    if not pattern_words:
        return False
    window = text[max(0, end - reach) : end].casefold()
    return any(re.search(rf"(?<![^\W\d_]){re.escape(word)}", window) for word in pattern_words)


def _chained(text: str, match: re.Match) -> bool:
    """True when another group of digits is joined on by one space or hyphen, as in a card."""
    return bool(
        _CHAIN_LEFT.search(text[max(0, match.start() - 3) : match.start()])
        or _CHAIN_RIGHT.match(text, match.end())
    )


def _aadhaar(text: str, label_words: frozenset[str]) -> list[Finding]:
    found = []
    for match in _AADHAAR.finditer(text):
        raw = match.group()
        labelled = _words_before(label_words, text, match.start(), _LABEL_REACH)
        misread = any(char.isalpha() for char in raw)
        if misread and not labelled:
            continue  # "B" and "S" are only digits when something says this is an Aadhaar
        groups = [len(group) for group in _BREAKS.split(raw)]
        if not labelled and groups not in ([12], [4, 4, 4]):
            continue  # an odd grouping is more likely a date, a bill number or a phone
        if _chained(text, match) and not labelled:
            continue
        digits = "".join(char for char in raw.translate(_MISREAD) if char.isdigit())
        score = _AADHAAR_VALID if verhoeff_valid(digits) else _AADHAAR_BAD
        score += _AADHAAR_LABEL_BONUS if labelled else 0
        score -= _AADHAAR_MISREAD_PENALTY if misread else 0
        if not labelled and groups == [12]:
            score -= _AADHAAR_BARE_PENALTY  # any 12 digits in a row, nothing says Aadhaar
        found.append(_finding(Kind.AADHAAR, match, round(min(score, 0.99), 2)))
    return found


def _phones(text: str) -> list[Finding]:
    return [
        _finding(Kind.PHONE, match, 0.95 if match["prefix"] else 0.8)
        for match in _PHONE.finditer(text)
        if not _chained(text, match)
    ]


def _words_then_end(words: frozenset[str], after: str) -> re.Pattern | None:
    """Matches one of the words, then `after`, at the very end of the text it is searched in."""
    if not words:
        return None
    # Longest first, so "Tamil Nadu" is tried before a shorter word that starts the same.
    escaped = (re.escape(w).replace(r"\ ", r"\s+") for w in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?<![^\W\d_])(?:{'|'.join(escaped)}){after}$", re.IGNORECASE)


def _pins(text: str, label_words: frozenset[str], states: frozenset[str]) -> list[Finding]:
    """Six digits count as a PIN code only with a clue: a PIN word, a place and dash, an address end."""
    label = _words_then_end(label_words, r"\s*[:.\-–—]?\s*")
    state = _words_then_end(states, r"[\s,]*")
    found = []
    for match in _PIN.finditer(text):
        before = text[max(0, match.start() - 60) : match.start()]
        if label and label.search(before):
            score = 0.9
        elif state and state.search(before):
            score = 0.8
        elif _PLACE_DASH.search(before):
            score = 0.7
        elif _ADDRESS_COMMA.search(before) and _ADDRESS_END.match(text, match.end()):
            score = 0.5
        else:
            continue
        found.append(_finding(Kind.PINCODE, match, score))
    return found
