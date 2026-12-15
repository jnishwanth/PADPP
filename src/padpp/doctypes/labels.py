"""Find a label on a page and read the value that belongs to it.

A label is found only where a cell starts: at the start of a line, or after a gap of two
spaces or more (the layout step makes a gap between columns at least three). So "Tax" is not
found inside "Interest on Tax" or in a sentence. Its value is the first cell to its right that
the caller accepts, or else the cell directly below it in its column, as under a row of headings.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from padpp.languages import Language, get_language
from padpp.models import Page

_CELL = re.compile(r"\S+(?: \S+)*")  # words one space apart make one cell
_HAS_DIGIT = re.compile(r"\d")
# A mark between a label and its value. A colon or equals sign may touch the value. A dash is
# a separator only when it stands alone: "- 300.00" is 300.00, but "-1,020.89" is a minus.
_SEPARATOR = re.compile(r"(?:\s*[:=]\s*|\s*[-\u2013\u2014]\s+)+")


@dataclass(frozen=True)
class LabelHit:
    raw: str
    start: int  # where the value is in the page's text
    end: int
    confidence: float  # the lowest of its words'
    label_start: int = 0
    label_end: int = 0
    deducted: bool = False  # the line began "Less": the amount is taken off


def span_confidence(page: Page, start: int, end: int) -> float:
    """The lowest confidence among the words that overlap the span. 1.0 if there are none."""
    seen = [w.confidence for w in page.words if w.start < end and w.end > start]
    return min(seen, default=1.0)


def label_spans(
    page: Page, label: str, language: Language | None = None
) -> Iterator[tuple[int, int, bool]]:
    """Where the label stands in a cell, as (start, end, taken_off). Case is ignored and so
    are the spaces inside it, because a reader may drop them."""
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
            if not taken_off:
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
) -> LabelHit | None:
    """The value of the first label in the list that has one. `accept` says whether a cell can
    be the value; without it a value must hold a digit.

    A row with a quantity and a rate before the amount ("Fixed Charges  2  150  300.00") has
    several acceptable cells. With `last_in_run` the value is the last of the first run of
    accepted cells, which is the amount. A cell that is not accepted ends the run, so a box
    beside the row ("Balance as of ...  3,200.00") is not reached.

    `language` holds the word for "Less". Without it the page's own language is looked up in
    the packaged config/languages/.
    """
    accept = accept or (lambda raw: bool(_HAS_DIGIT.search(raw)))
    for label in labels:
        for start, end, taken_off in label_spans(page, label, language):
            hit = _value_right(page, start, end, label, accept, last_in_run) or _value_below(
                page, start, end, accept
            )
            if hit:
                return LabelHit(*hit, label_start=start, label_end=end, deducted=taken_off)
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
    page: Page, start, end, label: str, accept, last_in_run: bool
) -> tuple[str, int, int, float] | None:
    text = page.text
    line_end = text.find("\n", end)
    line_end = len(text) if line_end < 0 else line_end
    at = end
    # "No." ends with a point that is the label's, not the value's.
    if label[-1:].isalpha() and text[at : at + 1] == ".":
        at += 1
    best = None
    for cell_start, cell_end in _cells(text, at, line_end):
        raw = text[cell_start:cell_end]
        if lead := _SEPARATOR.match(raw):
            raw = raw[lead.end() :]
        if raw and accept(raw):
            best = (raw, cell_end - len(raw), cell_end)
            if not last_in_run:
                break
        elif best:
            break
    if best is None:
        return None
    raw, cell_start, cell_end = best
    return raw, cell_start, cell_end, span_confidence(page, cell_start, cell_end)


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
    return raw, cell_start, cell_end, span_confidence(page, cell_start, cell_end)
