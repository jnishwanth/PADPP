"""Readers for the plain values of a deed: where and when it was registered, what was paid, the
property, and what lies on each side of it.

Each reader looks in the part of the text where its value can be, and returns the value with its
(start, end) in that text, or None. A value is read only when it has the shape of that value: a
date that is not a real date, or a number with no digit, is not one.
"""

import re
from decimal import Decimal

from padpp.doctypes.sale_deed.wording import MONEY, any_of, flex, labels, squeeze
from padpp.languages import Language
from padpp.values.dates import parse_date
from padpp.values.numbers import parse_amount
from padpp.values.words import words_to_number

Found = tuple[object, int, int]
# A date as numbers ("26-03-2026") or with the month in words ("26th March 2026").
_DATE = re.compile(
    r"(?<![\w/\-])\d{1,2}(?:[-/.]\d{1,2}[-/.]|(?:st|nd|rd|th)?\s+[^\W\d_]+\s+)\d{2,4}(?!\w)"
)
# How far back from a date a word of registration may stand to say it is the registration's.
DATE_REACH = 200
_ID = r"[A-Za-z0-9][A-Za-z0-9\-/]*"
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_PLACE_WORD = re.compile(r"[^\W\d_][\w.'’\-]*")
MAX_PLACE_WORDS = 4
MAX_OFFICE_WORDS = 3
# A boundary's value is continued on the next line if that line starts nearly as far right.
INDENT_SLACK = 3


def document_number(text: str, window: tuple[int, int], language: Language) -> Found | None:
    label = any_of(labels(language, "document_number")).search(text, *window)
    if label is None:
        return None
    value = re.compile(rf"[\s:.\-]*({_ID})").match(text, label.end(), window[1])
    if value is None or not re.search(r"\d", value[1]):
        return None
    return value[1], value.start(1), value.end(1)


def registration_date(
    text: str, window: tuple[int, int], language: Language, code: str = "en"
) -> Found | None:
    """The first date in the window that has a word of registration shortly before it."""
    words = any_of(labels(language, "registration_date"))
    for found in _DATE.finditer(text, *window):
        read = parse_date(found[0], code)
        if read is None:
            continue
        before = text[max(window[0], found.start() - DATE_REACH) : found.start()]
        if words.search(before):
            return read, found.start(), found.end()
    return None


def office(text: str, window: tuple[int, int], language: Language) -> Found | None:
    """The words after "Sub-Registrar Office" (on the same line, or after a comma), up to a word
    like "on" that is not part of a place's name."""
    label = any_of(labels(language, "sub_registrar_office")).search(text, *window)
    if label is None:
        return None
    start = re.compile(r"[,:\s\-]*").match(text, label.end(), window[1]).end()
    line_end = text.find("\n", start, window[1])
    words = _place_words(text[start : line_end if line_end != -1 else window[1]], language)
    if not words:
        return None
    first, last = start + words[0].start(), start + words[-1].end()
    return squeeze(text[first:last]), first, last


def _place_words(line: str, language: Language) -> list[re.Match]:
    """The words at the start of the line that make a place's name: up to three, none of them a
    word like "on" or "at" and none with a digit or a mark in it."""
    leads = {w.casefold() for w in labels(language, "place_lead")}
    taken = []
    for word in re.finditer(r"\S+", line):
        if (
            len(taken) == MAX_OFFICE_WORDS
            or word[0].casefold() in leads
            or not _PLACE_WORD.fullmatch(word[0])
        ):
            break
        taken.append(word)
    return taken


def fee(text: str, window: tuple[int, int], language: Language, name: str) -> Found | None:
    """The amount that follows "Stamp Duty" or "Registration Fee" (`name`)."""
    for label in any_of(labels(language, name)).finditer(text, *window):
        sum_ = re.compile(rf"[\s:.\-]*({MONEY.pattern})", re.IGNORECASE).match(
            text, label.end(), window[1]
        )
        amount = parse_amount(sum_[1]) if sum_ else None
        if amount is not None:
            return amount, sum_.start(1), sum_.end(1)
    return None


def price(
    text: str, window: tuple[int, int], language: Language
) -> tuple[Found | None, Found | None]:
    """The price in figures, and the price in words if the words that follow it make a number.
    Both are amounts, written the Indian way or not."""
    for label in any_of(labels(language, "consideration")).finditer(text, *window):
        figure = MONEY.search(text, label.end(), label.end() + 80)
        amount = parse_amount(figure[0]) if figure else None
        if amount is None:
            continue
        words = re.compile(r"\s*\(([^()]{3,300})\)").match(text, figure.end(), window[1])
        in_words = words_to_number(words[1]) if words else None
        spoken = None if in_words is None else (Decimal(in_words), words.start(1), words.end(1))
        return (amount, figure.start(), figure.end()), spoken
    return None, None


def property_parts(text: str, window: tuple[int, int], language: Language) -> dict[str, Found]:
    """Survey and plot number, extent, village, taluk and district, from the schedule's words
    before the boundaries. The first survey and plot are the property's; the last extent is the
    plot's, when an earlier one is the whole holding's."""
    found: dict[str, Found] = {}
    for name, key in (("survey_number", "survey_number"), ("plot_number", "plot_number")):
        label = any_of(labels(language, name)).search(text, *window)
        value = (
            re.compile(rf"[\s:.\-]*({_ID})").match(text, label.end(), window[1]) if label else None
        )
        if value and re.search(r"\d", value[1]):
            found[key] = (value[1], value.start(1), value.end(1))
    extent = _extent(text, window, language)
    if extent:
        found["area"], found["area_unit"] = extent
    for name in ("village", "taluk", "district"):
        place = _place(text, window, language, name)
        if place:
            found[name] = place
    return found


def _extent(text, window, language) -> tuple[Found, Found] | None:
    units = "|".join(flex(unit) for unit in labels(language, "area_unit"))
    if not units:
        return None
    pattern = re.compile(
        rf"(?<!\w)(?:{'|'.join(flex(w) for w in labels(language, 'extent'))})\s*({_NUMBER})\s*({units})(?!\w)",
        re.IGNORECASE,
    )
    last = None
    for last in pattern.finditer(text, *window):
        pass
    if last is None:
        return None
    return (
        (last[1], last.start(1), last.end(1)),
        (squeeze(last[2]), last.start(2), last.end(2)),
    )


def _place(text: str, window: tuple[int, int], language: Language, name: str) -> Found | None:
    """The words just before "Village", "Taluk" or "District", back to a comma or a word like "at"."""
    leads = {w.casefold() for w in labels(language, "place_lead")}
    for keyword in any_of(labels(language, name)).finditer(text, *window):
        before = text[window[0] : keyword.start()]
        taken = []
        for word in reversed(list(re.finditer(r"\S+", before))):
            if (
                len(taken) == MAX_PLACE_WORDS
                or word[0].casefold() in leads
                or not _PLACE_WORD.fullmatch(word[0])
            ):
                break
            taken.append(word)
        if taken:
            first, last = window[0] + taken[-1].start(), window[0] + taken[0].end()
            return squeeze(text[first:last]), first, last
    return None


def boundaries(text: str, window: tuple[int, int], language: Language) -> dict[str, Found]:
    """What lies on each side. A side's wording is kept as printed, joined to one line: a value
    that wraps is continued on the lines under it that start about as far right as it does."""
    sides = {
        side: re.compile(
            rf"^([ \t]*)(?:{'|'.join(flex(w) for w in labels(language, side))})[ \t]*[-–—:]*[ \t]+(\S.*)$",
            re.IGNORECASE | re.MULTILINE,
        )
        for side in ("north", "south", "east", "west")
    }
    here = text[window[0] : window[1]]
    lines = []  # (start, end) of each line, in the text
    at = window[0]
    for line in here.split("\n"):
        lines.append((at, at + len(line)))
        at += len(line) + 1
    found: dict[str, Found] = {}
    for index, (start, stop) in enumerate(lines):
        line = text[start:stop]
        for side, pattern in sides.items():
            hit = pattern.match(line)
            if hit is None or side in found:
                continue
            column = hit.start(2)
            last = stop
            for later_start, later_stop in lines[index + 1 :]:
                next_line = text[later_start:later_stop]
                indent = len(next_line) - len(next_line.lstrip(" "))
                if (
                    not next_line.strip()
                    or not column - INDENT_SLACK <= indent <= column + INDENT_SLACK
                    or _is_side(next_line, sides)
                ):
                    break
                last = later_stop
            first = start + column
            written = squeeze(text[first:last])
            found[side] = (written, first, first + len(text[first:last].rstrip()))
    return found


def _is_side(line: str, sides: dict[str, re.Pattern]) -> bool:
    return any(pattern.match(line) for pattern in sides.values())
