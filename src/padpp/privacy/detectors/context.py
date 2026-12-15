"""Personal values given away by the words around them: "Consumer No", "S/o", "residing at".

Every word it looks for is in config/languages/, so a new language needs a file and no code.
"""

import re
import unicodedata
from pathlib import Path

from padpp.languages import Language, get_language
from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank

SCORE = 0.9
MAX_NAME_WORDS = 4
MAX_ADDRESS = 250
# A word of a name: letters, with a ' or - inside, and perhaps the dot of an initial.
_WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*\.?")
_SEPARATOR = r"[\s:.\-–—]*"
# A value begins with a letter or digit of any script ([^\W_] and \d are Unicode) and goes on to
# the next space or mark of punctuation. "\w" is not used for the rest because it leaves out
# the vowel signs of Indian scripts, which are marks and not letters.
_VALUE = re.compile(r"[^\W_][^\s,;:()]*(?:[ ]\d{3,}[^\s,;:()]*)*")
# Six digits, the first not a zero in any script. Check with `_pin`, which knows what a zero is.
_PIN_SHAPE = re.compile(r"(?<!\d)\d{6}(?!\d)")
_BLANK_LINE = re.compile(r"\n\s*\n")
MIN_DIGITS = 3
# A survey or plot number may be as short as "45/2" or "13-J": one digit is enough there.
MIN_DIGITS_FOR = {Kind.SURVEY_NO: 1, Kind.PLOT_NO: 1}
# A gap this wide, or a tab, is a gap between boxes or cells, not between words.
_GAP = re.compile(r" {3,}|\t")
# Page text puts a word where it sat, to within a few characters, so lines of one box begin
# at about the same column.
EDGE_TOLERANCE = 6
MAX_BOX_LINES = 5


def _phrases(words: frozenset[str]) -> re.Pattern | None:
    """Any of the phrases, as whole words, longest first. A space may be any run of spaces."""
    if not words:
        return None
    parts = (re.escape(w).replace(r"\ ", r"\s+") for w in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?<![^\W_])(?:{'|'.join(parts)})(?![^\W_])", re.IGNORECASE)


def _pin(text: str, start: int = 0, end: int | None = None) -> re.Match | None:
    """The first PIN code between `start` and `end`: six digits, the first not a zero of any script."""
    for match in _PIN_SHAPE.finditer(text, start, len(text) if end is None else end):
        if unicodedata.digit(match.group()[0]) != 0:
            return match
    return None


def _is_capital(word: str) -> bool:
    """A name starts with a capital. In a script with no capitals, any letter will do."""
    return not word[0].islower()


class ContextDetector:
    name = "context"
    rank = Rank.CONTEXT

    def __init__(self, languages: Path | None = None):
        # The folder of language files the service was given. None is the one beside the code.
        self.languages = languages

    def find(self, text: str, language: str) -> list[Finding]:
        try:
            words = get_language(language, self.languages)
        except KeyError:
            words = get_language("en", self.languages)
        found = [
            *_numbers(text, words),
            *_handles(text, words),
            *_places(text, words),
            *_prices(text, words),
            *_extents(text, words),
            *_names(text, words),
            *_addresses(text, words),
            *_boxed_addresses(text, words),
            *_cell_addresses(text),
        ]
        return sorted(found, key=lambda f: (f.start, f.end))


def _finding(kind: Kind, start: int, end: int) -> Finding:
    return Finding(kind, start, end, Source.deterministic, SCORE)


def _numbers(text: str, language: Language) -> list[Finding]:
    found = []
    for kind_name, labels in language.number_labels.items():
        labelled = _phrases(labels)
        if not labelled:
            continue
        for label in labelled.finditer(text):
            start = label.end() + len(re.match(_SEPARATOR, text[label.end() :]).group())
            value = _VALUE.match(text, start)
            kind = Kind[kind_name]
            # A full stop that ends the sentence is not part of the number.
            number = value.group().rstrip(".") if value else ""
            if sum(c.isdigit() for c in number) >= MIN_DIGITS_FOR.get(kind, MIN_DIGITS):
                found.append(_finding(kind, value.start(), value.start() + len(number)))
    return found


_HANDLE = re.compile(r"[^\s,;:]+@[^\s,;:]+")


def _handles(text: str, language: Language) -> list[Finding]:
    found = []
    for kind_name, labels in language.handle_labels.items():
        labelled = _phrases(labels)
        for label in labelled.finditer(text) if labelled else ():
            start = label.end() + len(re.match(_SEPARATOR, text[label.end() :]).group())
            handle = _HANDLE.match(text, start)
            if handle:
                found.append(_finding(Kind[kind_name], handle.start(), handle.end()))
    return found


def _places(text: str, language: Language) -> list[Finding]:
    """The capitalised word after a place label: a TANGEDCO bill's "Section PERUNDURAI" is the
    office that serves the customer's town. A number or a word in small letters is not one."""
    found = []
    for kind_name, labels in language.place_labels.items():
        labelled = _phrases(labels)
        for label in labelled.finditer(text) if labelled else ():
            start = label.end() + len(re.match(_SEPARATOR, text[label.end() :]).group())
            word = _WORD.match(text, start)
            if word and _is_capital(word.group()):
                place = word.group().rstrip(".")
                found.append(_finding(Kind[kind_name], word.start(), word.start() + len(place)))
    return found


# After a price label: an optional "of", a currency mark, then the figure. "Rs." may end a line,
# with the figure on the next.
_CURRENCY = r"[\s:.\-]*(?:of\s+)?(?:rs\.?|inr|₹)?[\s:.\-]*"
_FIGURE = re.compile(r"\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d{4,}(?:\.\d{1,2})?")
PRICE_REACH = 40  # characters from the label to the figure
WORDS_REACH = 200  # characters from "Rupees" to "Only"


def _prices(text: str, language: Language) -> list[Finding]:
    """The figure after a price label, and the same sum in words if they follow it."""
    labelled = _phrases(language.price_labels)
    if not labelled:
        return []
    found = []
    for label in labelled.finditer(text):
        lead = re.match(_CURRENCY, text[label.end() : label.end() + PRICE_REACH], re.IGNORECASE)
        figure = _FIGURE.match(text, label.end() + lead.end())
        if not figure:
            continue
        found.append(_finding(Kind.AMOUNT, figure.start(), figure.end()))
        if words := _amount_in_words(text, figure.end(), language):
            found.append(words)
    return found


# A figure of an area: "2,400", "0.25", or "2-10" (2 acres 10 guntas). Not inside a longer number.
_AREA_FIGURE = r"(?<![\d.,\-/])(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:[.\-]\d+)?"


def _units(units: frozenset[str]) -> str | None:
    """The units as one pattern, longest first. A dot may be left out and a space may be any run
    of spaces or none: "sq. ft." matches "Sq.Ft" and "sq ft"."""
    if not units:
        return None
    parts = (
        re.escape(unit).replace(r"\.", r"\.?").replace(r"\ ", r"\s*")
        for unit in sorted(units, key=len, reverse=True)
    )
    return rf"(?:{'|'.join(parts)})(?![^\W_])"


def _extents(text: str, language: Language) -> list[Finding]:
    """A figure followed by a unit of area, and any more that follow it ("6 Acres 3 Guntas")."""
    unit = _units(language.area_units)
    if not unit:
        return []
    one = rf"{_AREA_FIGURE}\s*{unit}"
    pattern = re.compile(rf"{one}(?:\s+(?:and\s+)?{one})*", re.IGNORECASE)
    return [_finding(Kind.EXTENT, m.start(), m.end()) for m in pattern.finditer(text)]


def _amount_in_words(text: str, start: int, language: Language) -> Finding | None:
    """ "(Rupees Twenty Three Lakh Two Thousand Only)" right after a figure: the words between."""
    opening, closing = _phrases(language.amount_words_start), _phrases(language.amount_words_end)
    if not (opening and closing):
        return None
    begin = re.match(r"[/\-\s(]*", text[start:])
    word = opening.match(text, start + begin.end())
    if not word:
        return None
    first = word.end() + len(re.match(r"\s*", text[word.end() :]).group())
    end = closing.search(text, first, first + WORDS_REACH)
    if not end:
        return None
    last = first + len(text[first : end.start()].rstrip())
    return _finding(Kind.AMOUNT, first, last) if last > first else None


_WRAPPED = re.compile(r"[ \t]*\n[ \t]*((?:[^\W\d_]+(?:['’\-][^\W\d_]+)*[ \t]?){1,3})[ \t]*(?=\n|$)")


def _name_at(text: str, start: int, titles: frozenset[str]) -> tuple[int, int] | None:
    """The name that starts at or after `start`: capitalised words on one line, after any titles."""
    start += len(re.match(_SEPARATOR, text[start:]).group())
    position, taken = start, []
    while len(taken) < MAX_NAME_WORDS:
        word = _WORD.match(text, position)
        if not word or not _is_capital(word.group()):
            break
        bare = word.group().rstrip(".").casefold()
        if not taken and bare in titles:
            position = word.end() + len(re.match(r"\s*", text[word.end() :]).group())
            continue
        taken.append(word)
        gap = re.match(r"[ \t]+", text[word.end() :])
        if not gap:
            break
        position = word.end() + gap.end()
    # Initials alone are not a name.
    if not any(len(w.group().rstrip(".")) > 1 for w in taken):
        return None
    end = taken[-1].end() - (1 if taken[-1].group().endswith(".") else 0)
    # A name in a narrow box wraps: "Murugan" ends the line and "Selvaraj" is alone on the next.
    # The next line is taken only if it holds nothing but capitalised words.
    wrapped = _WRAPPED.match(text, end)
    more = wrapped.group(1).split() if wrapped else []
    if more and len(taken) + len(more) <= MAX_NAME_WORDS and all(map(_is_capital, more)):
        end = wrapped.end(1)
    return taken[0].start(), end


def _names(text: str, language: Language, relations_only: bool = False) -> list[Finding]:
    found = []
    for pattern, alone in (
        (_phrases(language.name_triggers), False),
        (_phrases(language.name_alone_triggers), True),
    ):
        for trigger in pattern.finditer(text) if pattern else ():
            name = _name_at(text, trigger.end(), language.titles)
            if not name:
                continue
            # "North by : Land belonging to X" has no name after "North by". A full stop
            # counts as the end only if the line ends there too: "Plot No. 31-H" goes on.
            if alone and not re.match(r"[ \t]*(?:$|[,;\n]|\.[ \t]*(?:$|\n))", text[name[1] :]):
                continue
            found.append(_finding(Kind.PERSON, *name))
    if relations_only:
        return found
    titled = _phrases(language.titles)
    for title in titled.finditer(text) if titled else ():
        after = title.end()
        if text[after : after + 1] == ".":
            after += 1
        if not re.match(r"\s", text[after : after + 1]):
            continue
        name = _name_at(text, after, language.titles)
        if name:
            found.append(_finding(Kind.PERSON, *name))
    return found


def _address_from(text: str, start: int, stops: re.Pattern | None) -> Finding | None:
    """The address that begins at `start`, to its PIN code or else to a stop word or the end of
    the paragraph."""
    window = text[start : start + MAX_ADDRESS]
    blank = _BLANK_LINE.search(window)
    limit = blank.start() if blank else len(window)
    pin = _pin(window, 0, limit)
    stop = stops.search(window, 0, limit) if stops else None
    # A stop word before the PIN code ends it: the PIN code is someone else's.
    if pin and not (stop and stop.start() < pin.start()):
        end = pin.end()
    else:
        end = stop.start() if stop else limit
    address = window[:end].rstrip(" ,;.\n\t")
    return _finding(Kind.ADDRESS, start, start + len(address)) if address else None


def _addresses(text: str, language: Language) -> list[Finding]:
    triggers, stops = _phrases(language.address_triggers), _phrases(language.address_stops)
    found = []
    for trigger in triggers.finditer(text) if triggers else ():
        start = trigger.end() + len(re.match(_SEPARATOR, text[trigger.end() :]).group())
        if address := _address_from(text, start, stops):
            found.append(address)
    # "Lakshmikanth Gowda, S/o. Thimmegowda, No. 95/7, ..." has no "residing at": the address
    # follows the father's name after a comma, and starts with a house word.
    starts = _phrases(language.address_starts)
    for name in _names(text, language, relations_only=True) if starts else ():
        after = re.match(r"\s*,\s*", text[name.end :])
        begin = name.end + after.end() if after else None
        if begin and starts.match(text, begin) and (address := _address_from(text, begin, stops)):
            found.append(address)
    return found


def _boxed_addresses(text: str, language: Language) -> list[Finding]:
    """An address in a box beside other boxes: the first line follows its label, and the lines
    below begin at the same left edge. Each line is a finding of its own, so that the words of
    the box beside it, which sit between them in the text, are not hidden."""
    labels = _phrases(language.address_labels)
    if not labels:
        return []
    lines, offset = [], 0
    for line in text.split("\n"):
        lines.append((offset, line))
        offset += len(line) + 1
    found = []
    for number, (start, line) in enumerate(lines):
        for label in labels.finditer(line):
            wide = label.start() == 0 or line[max(0, label.start() - 2) : label.start()] == "  "
            column = label.end() + len(re.match(r"[ :\-]*", line[label.end() :]).group())
            if not wide or column >= len(line) or label.end() == column:
                continue
            found += _box(lines, number, column)
    return found


def _box(lines: list[tuple[int, str]], number: int, column: int) -> list[Finding]:
    found = []
    for start, line in lines[number : number + MAX_BOX_LINES]:
        edge = _edge(line, column, first=not found)
        if edge is None:
            break
        gap = _GAP.search(line, edge)
        end = gap.start() if gap else len(line)
        segment = line[edge:end].rstrip()
        found.append(_finding(Kind.ADDRESS, start + edge, start + edge + len(segment)))
        if _pin(segment):
            break
    return found


def _edge(line: str, column: int, first: bool) -> int | None:
    """Where the box's text begins on this line: at the column on its first line, and on the
    later ones the first word that begins within a few columns of it after a space."""
    if first:
        return column
    for at in range(max(1, column - EDGE_TOLERANCE), column + EDGE_TOLERANCE + 1):
        if at < len(line) and line[at] != " " and line[at - 1] == " ":
            return at
    return None


def _cell_addresses(text: str) -> list[Finding]:
    """In a row of tab-separated cells, a cell that ends in a PIN code and holds commas is an
    address. Whatever its heading says."""
    found, offset = [], 0
    for line in text.split("\n"):
        if "\t" in line:
            at = 0
            for cell in line.split("\t"):
                stripped = cell.strip()
                end_pin = _pin(stripped, max(0, len(stripped) - 6))
                if stripped.count(",") >= 2 and end_pin and end_pin.end() == len(stripped):
                    begin = offset + at + cell.index(stripped)
                    found.append(_finding(Kind.ADDRESS, begin, begin + len(stripped)))
                at += len(cell) + 1
        offset += len(line) + 1
    return found
