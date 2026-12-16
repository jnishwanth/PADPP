"""Find a label on a page and read the value that belongs to it.

A label is found only where a cell starts: at the start of a line, or after a gap of two
spaces or more (the layout step makes a gap between columns at least three). So "Tax" is not
found inside "Interest on Tax" or in a sentence. Its value is the first cell to its right that
the caller accepts, or else the cell directly below it in its column, as under a row of headings.

Some bills print several pairs on a line one space apart: "Opening KWH: 22150 Closing KWH: 22388".
A caller that expects this asks for `inline` labels and gives a `stop` test: a label inside a
cell then counts when a space comes before it and a colon after it, and a value ends where the
next label with a colon begins.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal

from padpp.languages import Language, get_language
from padpp.models import Page
from padpp.values.numbers import parse_amount

_CELL = re.compile(r"\S+(?: \S+)*")  # words one space apart make one cell
_HAS_DIGIT = re.compile(r"\d")
_DASH = re.compile(r"[-\u2013\u2014]")
_TWO_DECIMALS = re.compile(r"\.\d{2}(?!\d)")
_NUMBER = re.compile(r"[\d.,]+")
# A mark between a label and its value. A colon or equals sign may touch the value. A dash is
# a separator only when it stands alone: "- 300.00" is 300.00, but "-1,020.89" is a minus.
_SEPARATOR = re.compile(r"(?:\s*[:=]\s*|\s*[-\u2013\u2014]\s+)+")
_COLON_NEXT = re.compile(r"\.?[ \t]*:")  # what must follow a label inside a cell


@dataclass(frozen=True)
class LabelHit:
    raw: str
    start: int  # where the value is in the page's text
    end: int
    confidence: float  # the lowest of its words'
    label_start: int = 0
    label_end: int = 0
    deducted: bool = False  # the line began "Less": the amount is taken off
    # The rule could not tell a value from a heading, so the value is a guess: flag it.
    doubtful: bool = False


def span_confidence(page: Page, start: int, end: int) -> float:
    """The lowest confidence among the words that overlap the span. 1.0 if there are none."""
    seen = [w.confidence for w in page.words if w.start < end and w.end > start]
    return min(seen, default=1.0)


def label_spans(
    page: Page, label: str, language: Language | None = None, inline: bool = False
) -> Iterator[tuple[int, int, bool]]:
    """Where the label stands in a cell, as (start, end, taken_off). Case is ignored and so
    are the spaces inside it, because a reader may drop them.

    With `inline`, a label inside a cell counts too, if a space comes before it and a colon
    after it: "SC No: 104/2231 USC No: 112093847" has the label "USC No". Without the colon it
    is part of a longer name, as "Tax" is in "Interest on Tax 0.00"."""
    pieces = [re.escape(c) for c in label if not c.isspace()]
    if not pieces:
        return
    pattern = re.compile(r"[ \t]*".join(pieces), re.IGNORECASE)
    language = language or _language(page)
    text = page.text
    for found in pattern.finditer(text):
        before = text[text.rfind("\n", 0, found.start()) + 1 : found.start()]
        cell_so_far = re.split(r" {2,}", before)[-1]
        taken_off = False
        if cell_so_far.strip():
            taken_off = _is_deduction(cell_so_far, language)
            inside = inline and before.endswith(" ") and _COLON_NEXT.match(text, found.end())
            if not taken_off and not inside:
                continue
        # "Tax" is not the start of "Taxes", but "No" may touch the number: "No.6049".
        if found.end() < len(text) and text[found.end()].isalpha():
            continue
        yield found.start(), found.end(), taken_off


def find_labelled(
    page: Page,
    labels: list[str],
    accept: Callable[[str], bool] | None = None,
    last_in_run: bool = False,
    language: Language | None = None,
    is_heading: Callable[[str], bool] | None = None,
    inline: bool = False,
    stop: Callable[[str], bool] | None = None,
) -> LabelHit | None:
    """The value of the first label in the list that has one. `accept` says whether a cell can
    be the value; without it a value must hold a digit.

    A row with a quantity and a rate before the amount ("Fixed Charges  2  150  300.00") has
    several acceptable cells. With `last_in_run` the value is the last of the first run of
    accepted cells, which is the amount. A cell that is not accepted ends the run, so a box
    beside the row ("Balance as of ...  3,200.00") is not reached.

    `is_heading` turns on a check for a field whose value can look like anything (a name). The
    cell to the right of a label may be the next heading of a row of headings, with the values
    on the row below. If the cell under the label is a known heading, the labels and values
    are in two columns and the cell is the value. If it is not, or there is nothing under the
    label, but the cell to the right has a cell under it, the cell on the right may be a
    heading, so the cell under the label is preferred and the hit is marked `doubtful`.

    `language` holds the word for "Less". Without it the page's own language is looked up in
    the packaged config/languages/.

    `inline` also finds a label inside a cell when a colon follows it (see `label_spans`). A
    label found where a cell starts is tried first. `stop` says whether some text begins with
    another label: the value ends before it, and nothing after it on the line is read, as in
    "Opening KWH: 22150 Closing KWH: 22388".
    """
    accept = accept or (lambda raw: bool(_HAS_DIGIT.search(raw)))
    language = language or _language(page)
    for label in labels:
        spans = list(label_spans(page, label, language))
        if inline:
            spans += [s for s in label_spans(page, label, language, inline=True) if s not in spans]
        for start, end, taken_off in spans:
            right = _value_right(page, start, end, label, accept, last_in_run, language, stop)
            hit = right or _value_below(page, start, end, accept)
            if hit:
                *hit, doubtful = hit
                if right and is_heading is not None:
                    hit, guessed = _heading_or_value(
                        page, start, end, tuple(hit), accept, is_heading
                    )
                    doubtful = doubtful or guessed
                return LabelHit(
                    *hit, label_start=start, label_end=end, deducted=taken_off, doubtful=doubtful
                )
    return None


def _language(page: Page) -> Language:
    try:
        return get_language(page.language)
    except KeyError:
        return get_language("en")


def _is_deduction(cell_so_far: str, language: Language) -> bool:
    word = cell_so_far.strip().rstrip(":").strip().casefold()
    return word in language.deduction_words


def _cells(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    for found in _CELL.finditer(text, start, end):
        yield found.start(), found.end()


def _value_right(
    page: Page, start, end, label: str, accept, last_in_run: bool, language, stop=None
):
    text = page.text
    line_end = text.find("\n", end)
    line_end = len(text) if line_end < 0 else line_end
    at = end
    # "No." ends with a point that is the label's, not the value's.
    if label[-1:].isalpha() and text[at : at + 1] == ".":
        at += 1
    cells = []
    dashed = []  # whether a dash with a space after it was dropped before the cell's value
    for cell_start, cell_end in _cells(text, at, line_end):
        raw = text[cell_start:cell_end]
        lead = _SEPARATOR.match(raw)
        dashed.append(bool(lead and _DASH.search(lead[0])))
        if lead:
            raw = raw[lead.end() :]
        value_start = cell_end - len(raw)
        if stop is not None:
            if stop(raw):
                dashed.pop()
                break  # the next "Label: value" pair: the rest of the line is not this label's
            before = _before_next_label(raw, stop)
            if before is not None:
                cells.append((before, value_start, value_start + len(before)))
                break
        cells.append((raw, value_start, cell_end))
    if not last_in_run:
        for raw, cell_start, cell_end in cells:
            if raw and accept(raw):
                return raw, cell_start, cell_end, span_confidence(page, cell_start, cell_end), False
        return None
    return _last_amount(page, cells, dashed, accept, language)


def _before_next_label(raw: str, stop) -> str | None:
    """The cell up to the first word that begins another label, or None if none does."""
    for found in re.finditer(r" ", raw):
        if stop(raw[found.end() :]):
            kept = raw[: found.start()].rstrip()
            return kept or None
    return None


def _last_amount(page: Page, cells, dashed, accept, language):
    """The amount at the end of a row that may carry a quantity and a rate before it, and
    whether that choice is a guess.

    The row is read from the first acceptable cell on. A cell that holds only numbers and
    rate or unit words ("@", "kWh", "Rs 5.80 per unit") is a connector: it is stepped over. Any
    other cell that is not acceptable ends the run. The value is the last acceptable cell.
    It is a guess (flagged) when:

    - a dash with a space after it comes between the label and the amount ("Total - 250.00"):
      it is a separator, or the sign of a credit, and nothing on the row says which;
    - an earlier cell in the run has two decimals, as an amount has, and nothing beside it
      says it is a rate: "300.00  280.00" may be this period and the last;
    - the value is a whole number, and a cell with two decimals follows after something that
      is not a label: "2  -  300.00".
    """
    words = (language.rate_words | language.unit_words) if language else frozenset()
    kinds = [_kind(raw, accept, words) for raw, _, _ in cells]
    first = next((i for i, kind in enumerate(kinds) if kind == "value"), None)
    if first is None:
        return None
    last, end = first, first
    while end < len(cells) and kinds[end] in ("value", "connector"):
        if kinds[end] == "value":
            last = end
        end += 1
    doubt = any(dashed[: first + 1]) or any(
        _DASH.fullmatch(cells[j][0].strip()) for j in range(first)
    )
    for i in range(first, last):
        if (
            kinds[i] == "value"
            and _TWO_DECIMALS.search(cells[i][0])
            and not _multiplies(
                [cells[j][0] for j in range(first, last) if kinds[j] == "value"], cells[last][0]
            )
        ):
            beside = [kinds[j] for j in (i - 1, i + 1) if 0 <= j < len(cells)]
            doubt = doubt or "connector" not in beside
    if not _TWO_DECIMALS.search(cells[last][0]):
        for j in range(end, len(cells)):
            if _TWO_DECIMALS.search(cells[j][0]) and kinds[j] == "value":
                between = kinds[end:j]
                doubt = doubt or "label" not in between
                break
    raw, cell_start, cell_end = cells[last]
    return raw, cell_start, cell_end, span_confidence(page, cell_start, cell_end), doubt


def _multiplies(earlier: list[str], amount: str) -> bool:
    """Whether the two numbers just before the amount, multiplied, give it (to a paisa)."""
    numbers = [parse_amount(raw) for raw in earlier[-2:]]
    total = parse_amount(amount)
    if len(numbers) < 2 or total is None or None in numbers:
        return False
    return abs(numbers[0] * numbers[1] - total) <= Decimal("0.01")


def _kind(raw: str, accept, words) -> str:
    """value (acceptable), connector (numbers and rate or unit words only), label (some other
    word) or other (no letters and not acceptable, like a dash)."""
    if raw and accept(raw):
        return "value"
    tokens = [t for t in re.split(r"[\s/()]+", raw.casefold()) if t]
    only_numbers_and_rate_words = all(
        _NUMBER.fullmatch(t) or t == "@" or t in words for t in tokens
    )
    if tokens and only_numbers_and_rate_words and any(not _NUMBER.fullmatch(t) for t in tokens):
        return "connector"
    return "label" if re.search(r"[^\W\d_]", raw) else "other"


def _cell_under(page: Page, start: int, end: int) -> tuple[str, int, int] | None:
    """The cell on the next line that stands most under the text at [start, end)."""
    text = page.text
    line_start = text.rfind("\n", 0, start) + 1
    next_start = text.find("\n", end)
    if next_start < 0:
        return None
    next_start += 1
    next_end = text.find("\n", next_start)
    next_end = len(text) if next_end < 0 else next_end
    column = (start - line_start, end - line_start)
    best = None
    for cell_start, cell_end in _cells(text, next_start, next_end):
        overlap = min(column[1], cell_end - next_start) - max(column[0], cell_start - next_start)
        if overlap > 0 and (best is None or overlap > best[0]):
            best = (overlap, text[cell_start:cell_end], cell_start, cell_end)
    return best[1:] if best else None


def _heading_or_value(page, start, end, hit, accept, is_heading):
    """The hit, or the cell under the label if that is the likelier value, and whether the
    choice is a guess. See find_labelled."""
    raw, value_start, value_end, _confidence = hit
    if page.text.count("\n", 0, value_start) != page.text.count("\n", 0, end):
        return hit, False  # the value is already below the label
    under_label = _cell_under(page, start, end)
    under_value = _cell_under(page, value_start, value_end)
    if under_label is not None and is_heading(under_label[0]):
        return hit, False  # labels in one column, values in the next
    if under_label is not None and accept(under_label[0]):
        # The cell under the label can be the value: the one beside it may be a heading, and
        # that is no less likely because nothing stands under it. Prefer the one under the
        # label, and say it is a guess.
        raw, cell_start, cell_end = under_label
        return (raw, cell_start, cell_end, span_confidence(page, cell_start, cell_end)), True
    if under_value is None or is_heading(under_value[0]):
        return hit, False
    return hit, True


def _value_below(page: Page, start, end, accept) -> tuple[str, int, int, float] | None:
    text = page.text
    line_start = text.rfind("\n", 0, start) + 1
    next_start = text.find("\n", end)
    if next_start < 0:
        return None
    next_start += 1
    next_end = text.find("\n", next_start)
    next_end = len(text) if next_end < 0 else next_end
    column = (start - line_start, end - line_start)
    best = None
    for cell_start, cell_end in _cells(text, next_start, next_end):
        overlap = min(column[1], cell_end - next_start) - max(column[0], cell_start - next_start)
        raw = text[cell_start:cell_end]
        if overlap > 0 and accept(raw) and (best is None or overlap > best[0]):
            best = (overlap, raw, cell_start, cell_end)
    if best is None:
        return None
    _, raw, cell_start, cell_end = best
    return raw, cell_start, cell_end, span_confidence(page, cell_start, cell_end), False
