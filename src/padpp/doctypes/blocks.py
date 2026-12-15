"""Lines that belong together, found by where their words sit, never by their order.

An address wraps over several lines, and in a box with another column beside it the words of
that column can fall between the lines. Reading line by line then cuts the address. So a line
joins an address when its first word starts at the same left edge as the address's first line
(or, for text set against the right edge, ends at the same right edge), and it sits directly
below the last line joined. Words of other columns are stepped over.
"""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from statistics import median

from padpp.models import Page, Word
from padpp.readers.layout import COLUMN_GAP

# Two edges are the same if they are within this share of a line's height.
EDGE_TOLERANCE = 0.25
# The next line of one block starts at most this share of a line's height below the last, or
# this share of the page's usual distance from one line to the next, whichever is more. The
# second matters where lines are set loosely: a 9-point line on a 14-point pitch has a gap of 5.
MAX_GAP = 0.5
PITCH_SHARE = 0.6
# Words further apart than this many line heights are in different cells, as the text's gap of
# COLUMN_GAP characters is. A character is about half a line's height wide.
CELL_GAP = COLUMN_GAP * 0.5

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Segment:
    text: str
    start: int
    end: int
    box: Box
    confidence: float


def span_box(page: Page, start: int, end: int) -> Box | None:
    """The box around the words in the span, or None if they have no place on a page."""
    boxes = [w.box for w in _words_in(page, start, end) if w.box[2] > w.box[0]]
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


@dataclass(frozen=True)
class Block:
    """The lines that were joined, and whether the block was cut short by a label rule, so the
    caller cannot be sure it has all of it."""

    segments: list[Segment]
    shortened: bool = False


def lines_below(
    page: Page,
    start: int,
    end: int,
    left_only: bool = False,
    column_from: float | None = None,
    stop: Callable[[str], bool] | None = None,
) -> list[Segment]:
    return block_below(page, start, end, left_only, column_from, stop).segments


def block_below(
    page: Page,
    start: int,
    end: int,
    left_only: bool = False,
    column_from: float | None = None,
    stop: Callable[[str], bool] | None = None,
    foreign: Callable[[str, bool], bool] | None = None,
    check_from: int = 0,
    last_line: Callable[[str], bool] | None = None,
) -> Block:
    """The lines that continue the text at [start, end), top to bottom.

    `left_only` joins by the left edge alone. `column_from` is for a value that sits right of
    its label: a line is not joined if another cell starts between that left edge and its own,
    because that cell is the label of the next row.

    `stop` says whether some text begins with a label. A line that begins with one is not part
    of the block and ends it. A line with one in the middle is cut there, because in a tight
    layout a label set close beside the text lands in the same cell, and then the block ends.

    `foreign(text, others_follow)` says whether a line is of another kind, such as a short label
    with its value beside it. It ends the block. `others_follow` is whether another cell stands
    right of the line on its row. The first `check_from` joined lines are not asked: under a
    name label the first line is the name.

    `last_line(text)` says whether a line ends the block: an address ends at its PIN code, and
    whatever stands under that line is something else, however it looks.
    """
    anchor = span_box(page, start, end)
    if anchor is None:
        return Block([])
    anchor_row = page.text.count("\n", 0, start)
    height = median(w.box[3] - w.box[1] for w in _words_in(page, start, end))
    tolerance = EDGE_TOLERANCE * height
    max_gap = max(MAX_GAP * height, PITCH_SHARE * _pitch(page, height))
    bottom = anchor[3]
    joined: list[Segment] = []
    shortened = False
    for row in _rows(page):
        if row[0][0] <= anchor_row:
            continue
        cells = _cells([w for _, w in row], height)
        top = min(cell[0].box[1] for cell in cells)
        if top - bottom > max_gap:
            break
        candidate = next(
            (
                cell
                for cell in cells
                if abs(cell[0].box[0] - anchor[0]) <= tolerance
                or (not left_only and abs(cell[-1].box[2] - anchor[2]) <= tolerance)
            ),
            None,
        )
        if candidate is None:
            continue
        if column_from is not None and any(
            column_from - tolerance <= cell[0].box[0] < candidate[0].box[0] - tolerance
            for cell in cells
        ):
            break
        if candidate[0].box[1] - bottom > max_gap:
            break
        # A cell that is followed at once by a lone number or ID is a label with its value
        # ("Meter ID  ZZ123"), however it is worded. It is not a line of the block.
        at = cells.index(candidate)
        if at + 1 < len(cells) and _lone_value(cells[at + 1], page):
            shortened = True
            break
        if foreign is not None and len(joined) >= check_from:
            text = page.text[candidate[0].start : candidate[-1].end]
            if foreign(text, at + 1 < len(cells)):
                shortened = True
                break
        ends_here = False
        if stop is not None:
            cut = next(
                (
                    i
                    for i in range(len(candidate))
                    if stop(page.text[candidate[i].start : candidate[-1].end])
                ),
                None,
            )
            if cut == 0:
                shortened = True
                break
            if cut is not None:
                candidate, ends_here, shortened = candidate[:cut], True, True
        joined.append(_segment(page, candidate))
        if ends_here or (last_line is not None and last_line(joined[-1].text)):
            break
        bottom = max(w.box[3] for w in candidate)
    return Block(joined, shortened)


def _pitch(page: Page, height: float) -> float:
    """The usual distance from the top of one line to the top of the next on this page."""
    tops = sorted({round(min(w.box[1] for _, w in row), 1) for row in _rows(page)})
    steps = [b - a for a, b in pairwise(tops) if b - a > 0.3 * height]
    return median(steps) if steps else 0.0


def _lone_value(cell: list[Word], page: Page) -> bool:
    """A single word that holds a digit, as a number or an ID does."""
    return len(cell) == 1 and any(c.isdigit() for c in cell[0].text)


def _words_in(page: Page, start: int, end: int) -> list[Word]:
    return [w for w in page.words if w.start < end and w.end > start]


def _rows(page: Page) -> list[list[tuple[int, Word]]]:
    """The words of each text line, as (line number, word), and only words that have a place."""
    rows: dict[int, list[tuple[int, Word]]] = {}
    for word in page.words:
        if word.box[2] > word.box[0]:
            line = page.text.count("\n", 0, word.start)
            rows.setdefault(line, []).append((line, word))
    return [rows[line] for line in sorted(rows)]


def _cells(words: list[Word], height: float) -> list[list[Word]]:
    cells: list[list[Word]] = []
    for word in sorted(words, key=lambda w: w.box[0]):
        if cells and word.box[0] - cells[-1][-1].box[2] <= CELL_GAP * height:
            cells[-1].append(word)
        else:
            cells.append([word])
    return cells


def _segment(page: Page, cell: list[Word]) -> Segment:
    start, end = cell[0].start, cell[-1].end
    return Segment(
        page.text[start:end],
        start,
        end,
        (
            min(w.box[0] for w in cell),
            min(w.box[1] for w in cell),
            max(w.box[2] for w in cell),
            max(w.box[3] for w in cell),
        ),
        min(w.confidence for w in cell),
    )
