"""Words with positions become text.

Every reader (PDF now, OCR later) hands over words and boxes only, and this file is the one
place that decides what the text looks like. The rules for bills and deeds read that text, so
they behave the same whichever reader made the words.

What a rule needs most is a label and its value on the same line, and a column of values lined
up under their headings. So words go into lines by height, and gaps between words become spaces
in proportion to their width.
"""

import re
from statistics import median

from padpp.models import Page, Word
from padpp.readers.base import PageWords, RawWord

# A gap of this many characters or more is a gap between columns, not between words. Justified
# text stretches an ordinary gap to about two characters, so that is not enough.
COLUMN_GAP = 3
# Never pad further than this, so that a word with a wild position cannot make a huge line.
MAX_PADDING = 200
# Used when no word has any width, as in a text without positions.
FALLBACK_CHAR_WIDTH = 5.0


def build_page(words: PageWords, number: int, is_scan: bool, language: str = "en") -> Page:
    """The text of one page, and each word's place in it.

    Words whose middles are within half a line height share a line. A normal gap becomes one
    space. A gap between columns becomes at least three, and puts the next word where it sat
    on the page, so values under a heading line up with it. A line that starts away from the
    left edge of the page starts with spaces, for the same reason.
    """
    usable = [w for w in map(_squeezed, words.words) if w.text]
    char_width = _char_width(usable)
    page_left = min((w.box[0] for w in usable), default=0.0)
    lines: list[str] = []
    placed: list[Word] = []
    offset = 0  # where the current line starts in the text of the whole page
    for row in _rows(usable):
        text = ""
        for i, word in enumerate(row):
            if i:
                text += " " * _padding(word, row[i - 1], page_left, len(text), char_width)
            else:
                # A line that starts mid-page (a heading over the right-hand column, the
                # last line of an address in a box) keeps its indent.
                text += " " * _indent(word, page_left, char_width)
            start = offset + len(text)
            text += word.text
            placed.append(Word(word.text, start, start + len(word.text), word.box, word.confidence))
        lines.append(text)
        offset += len(text) + 1
    return Page(number, "\n".join(lines), placed, is_scan, language)


def _squeezed(word: RawWord) -> RawWord:
    """The word with each run of whitespace made a single space, so that its text can't break
    a line or hide behind a tab."""
    return RawWord(re.sub(r"\s+", " ", word.text).strip(), word.box, word.confidence)


def _char_width(words: list[RawWord]) -> float:
    widths = [(w.box[2] - w.box[0]) / len(w.text) for w in words if w.box[2] > w.box[0]]
    return median(widths) if widths else FALLBACK_CHAR_WIDTH


def _rows(words: list[RawWord]) -> list[list[RawWord]]:
    """Lines from top to bottom, each with its words from left to right."""
    rows: list[list[RawWord]] = []
    middle = height = 0.0  # of the row being filled: the average of its words so far
    for word in sorted(words, key=lambda w: ((w.box[1] + w.box[3]) / 2, w.box[0])):
        centre = (word.box[1] + word.box[3]) / 2
        if rows and abs(centre - middle / len(rows[-1])) <= 0.5 * height / len(rows[-1]):
            rows[-1].append(word)
            middle += centre
            height += word.box[3] - word.box[1]
        else:
            rows.append([word])
            middle, height = centre, word.box[3] - word.box[1]
    return [sorted(row, key=lambda w: w.box[0]) for row in rows]


def _indent(word: RawWord, page_left: float, char_width: float) -> int:
    return min(MAX_PADDING, max(0, round((word.box[0] - page_left) / char_width)))


def _padding(word: RawWord, before: RawWord, left: float, used: int, char_width: float) -> int:
    gap = (word.box[0] - before.box[2]) / char_width
    if gap < COLUMN_GAP:
        return max(1, round(gap))
    # Counting from the left edge of the page, not from the last word, so that a mistake in one
    # word's width does not carry along the line.
    wanted = round((word.box[0] - left) / char_width) - used
    return min(MAX_PADDING, max(COLUMN_GAP, wanted))
