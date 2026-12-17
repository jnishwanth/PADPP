"""The last check before a prompt leaves: is anything personal still in it?

It reads the finished prompt (our instructions, the field list and the document's text), not
only the text, and it does not repeat the detectors, which would miss the same things again.
It looks for three things:

1. Any original value of this document that was hidden, in any spelling the document used,
   ignoring case, spaces and punctuation. Also each part of a name of four letters or more,
   and the street part of an address, on their own.
2. ID shapes, loosely: an Aadhaar, PAN, phone, IFSC or email with odd spacing, or with letters
   that OCR reads for digits (O for 0, I and l for 1, S for 5, B for 8).
3. Any run of six digits or more, with separators, that is not a date or amount the rules read.

A text confirmed public has no hidden values and its reference numbers are meant to be there,
so it gets only the ID shapes. A hit says which check and which kind, never the value.
"""

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from padpp.models import Kind
from padpp.privacy.clean_text import CleanText
from padpp.values.numbers import to_ascii_digits
from padpp.values.separators import plain_separators

# A value this long (letters and digits only) is looked for anywhere, even inside other words.
# A shorter one only on its own: six digits in a row turn up by chance.
LONG = 8
# Shorter values are not looked for: two letters would match half the prompt.
SHORTEST = 3
NAME_PART = 4  # letters


@dataclass(frozen=True)
class ScanHit:
    reason: str  # original, name_part, address_part, id_shape or long_number
    kind: Kind


def scan_prompt(prompt: str, text: CleanText) -> list[ScanHit]:
    """Everything personal in the prompt. An empty list is the only answer that lets it go."""
    hits = id_shape_hits(prompt)
    if not text.confirmed_public:
        plain = _plain(prompt)
        hits += _originals(plain, _squash(plain), text)
        hits += _long_numbers(plain, text.allowed_numbers)
    return list(dict.fromkeys(hits))


# ---- 1. Original values ----


def _originals(plain: str, squashed: str, text: CleanText) -> list[ScanHit]:
    hits = []
    for token, (kind, value) in text.originals.items():
        for spelling in {value, *text.spellings.get(token, ())}:
            if _seen(_squash(spelling), plain, squashed):
                hits.append(ScanHit("original", kind))
            if kind == Kind.PERSON and any(_alone(part, plain) for part in _name_parts(spelling)):
                hits.append(ScanHit("name_part", kind))
            if kind == Kind.ADDRESS and any(part in squashed for part in _streets(spelling)):
                hits.append(ScanHit("address_part", kind))
    return hits


def _seen(value: str, plain: str, squashed: str) -> bool:
    if len(value) < SHORTEST:
        return False
    return value in squashed if len(value) >= LONG else _alone(value, plain)


def _name_parts(name: str) -> set[str]:
    """Each word of a name, and each word with its punctuation taken out: D'Souza is looked for
    as "souza" and as "dsouza"."""
    plain = _plain(name)
    # Runs of letters, marks and digits: the vowel signs of Tamil and Hindi are marks, and a
    # word must not be cut at them.
    runs = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in plain).split()
    parts = set(runs) | {_squash(word) for word in plain.split()}
    return {part for part in parts if len(part) >= NAME_PART and not part.isdigit()}


def _streets(address: str) -> set[str]:
    """The parts of an address before its town and district, which may be shown elsewhere in a
    document. With three parts or more, those are the last two. A piece of two parts may be a
    town and a district that the finder gave on its own ("PERUNDURAI, ERODE - 638052", and a
    bill prints the town again as its section office), so its first part counts only if it holds
    a digit, as a door number does."""
    parts = address.split(",")
    if len(parts) >= 3:
        kept = parts[:-2]
    elif len(parts) == 2 and any(c.isdigit() for c in parts[0]):
        kept = parts[:1]
    else:
        kept = []
    return {part for part in map(_squash, kept) if len(part) >= LONG}


def _alone(value: str, plain: str) -> bool:
    return bool(_pattern_alone(value).search(plain))


@lru_cache(maxsize=4096)
def _pattern_alone(value: str) -> re.Pattern:
    """The value with any spaces or punctuation between its characters, but not as part of a
    longer word or number."""
    letter, digit = r"[^\W\d_]", r"\d"
    if value.isalpha():
        before = rf"(?<!{letter})"
    else:
        # A code that starts with letters may follow a word directly: "RRNo.ZZ83798".
        before = rf"(?<!{digit})" if value[0].isdigit() else ""
    after = rf"(?!{digit if value[-1].isdigit() else letter})"
    return re.compile(before + r"[\W_]*".join(map(re.escape, value)) + after)


# ---- 2. ID shapes ----

# A digit, or a letter OCR reads for one (the text is in lower case by then).
_D = r"[0-9oilsb]"
# What may stand between the parts of an ID: a space, a tab, a line break, a dash (every kind
# of dash is "-" by then, and invisible characters are gone), a dot, a slash or an underscore.
_ID_SEP = r"[ \t\-./_\n\r]"
_UP_TO_3, _1_TO_3 = rf"{_ID_SEP}{{0,3}}", rf"{_ID_SEP}{{1,3}}"
# Between the boxes of a form, which a reader may give as a wide gap.
_BOX = rf"{_ID_SEP}{{1,8}}"
_L = r"[^\W\d_]"  # a letter
_ALNUM_BEFORE, _ALNUM_AFTER = r"(?<![^\W_])", r"(?![^\W_])"
_SHAPES = [
    # Twelve digits: in three groups of four or in one run, in six pairs, or one to a box as on
    # a form. Groups of equal size, so that two dates side by side are not one.
    (
        Kind.AADHAAR,
        (
            rf"{_ALNUM_BEFORE}(?:{_D}{{4}}{_UP_TO_3}{_D}{{4}}{_UP_TO_3}{_D}{{4}}"
            rf"|{_D}{{2}}(?:{_1_TO_3}{_D}{{2}}){{5}}|{_D}(?:{_1_TO_3}{_D}){{11}}){_ALNUM_AFTER}"
        ),
        9,
    ),
    # Five letters, four digits, a letter. Each group may be written whole or one to a box, as
    # on a form ("A B C D E 1 2 3 4 F", "ABCDE 1 2 3 4 F"). Only letters may not touch it, so
    # the PAN inside a GSTIN (29ABCDE1234F1Z5) is found too.
    (
        Kind.PAN,
        (
            rf"(?<!{_L})(?:{_L}{{5}}|{_L}(?:{_BOX}{_L}){{4}}){_ID_SEP}{{0,8}}"
            rf"(?:{_D}{{4}}|{_D}(?:{_BOX}{_D}){{3}}){_ID_SEP}{{0,8}}{_L}(?!{_L})"
        ),
        3,
    ),
    # Ten digits from 6 to 9, after +91 or 0, with up to three of space, dash, underscore or
    # line break anywhere between them.
    (
        Kind.PHONE,
        rf"{_ALNUM_BEFORE}(?:\+\s?91[ \-]?|0)?[6-9](?:[ \-_\n\r]{{0,3}}{_D}){{9}}{_ALNUM_AFTER}",
        8,
    ),
    # Four letters, a zero, six letters or digits.
    (Kind.IFSC, rf"{_ALNUM_BEFORE}[^\W\d_]{{4}}[0o][^\W_]{{6}}{_ALNUM_AFTER}", 1),
    (Kind.EMAIL, r"[\w.%+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[^\W\d_]{2,}", 0),
]
_COMPILED = [(kind, re.compile(pattern), digits) for kind, pattern, digits in _SHAPES]


def id_shape_hits(words: str) -> list[ScanHit]:
    """ID shapes in any text: a prompt, or an answer that skips the grounding check.

    The last number of each shape is how many real digits it needs, so that a word made only of
    letters like O, I and S is not read as an ID.
    """
    plain = _plain(words)
    return [
        ScanHit("id_shape", kind)
        for kind, pattern, digits in _COMPILED
        if any(sum(c.isdigit() for c in m.group()) >= digits for m in pattern.finditer(plain))
    ]


# ---- 3. Long numbers nobody explained ----

# Digits joined by commas, dots, dashes, slashes or underscores, or in groups of three to five
# joined by one space or by a dash with a space on either side or not ("3120 - 4550 - 1299"),
# as a card or an account is printed. Nothing is needed before it, so the digits of a code like
# ZZ88123456 count too. A line break does not join two numbers here: a bill prints its readings
# one under the other. Twelve digits across lines are still an Aadhaar shape above.
_NUMBER = re.compile(r"\d{3,5}(?:(?: ?[\-_] ?| )\d{3,5})+|\d(?:[\d,.\-/_]*\d)?")
MIN_DIGITS = 6


def _long_numbers(plain: str, allowed: frozenset[str]) -> list[ScanHit]:
    for match in _NUMBER.finditer(plain):
        digits = re.sub(r"\D", "", match.group())
        if len(digits) >= MIN_DIGITS and digits not in allowed:
            return [ScanHit("long_number", Kind.NUMBER)]
    return []


# ---- Shared ----


def _plain(words: str) -> str:
    """One form for every way of writing the same thing: compatibility forms folded (full-width
    letters), every dash a "-", invisible characters gone, lower case, and digits of any script
    as 0-9."""
    return to_ascii_digits(plain_separators(unicodedata.normalize("NFKC", words)).casefold())


def _squash(words: str) -> str:
    """Letters, marks and digits only."""
    return "".join(c for c in _plain(words) if unicodedata.category(c)[0] in "LMN")
