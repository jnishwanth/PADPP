"""Reads a web page into text, with the standard library's parser and nothing else.

Nothing is fetched: the parser only looks at the bytes it is given, and no link, picture,
stylesheet, script or entity declaration is followed or run. A page has no positions, so, as for
a Word file, its words get empty boxes.
"""

import re
from html.parser import HTMLParser

from padpp.models import Page, RawDocument, Word
from padpp.readers.base import ReadError

# Between the cells of a row, as in a Word file's table.
CELL_GAP = "   "
# What a reader never shows: its text is code, styling or a note for the machine.
_HIDDEN = frozenset({"script", "style", "noscript", "template", "title"})
# A tag that ends the line it is in and starts another.
_BLOCKS = frozenset(
    {
        "address", "article", "aside", "blockquote", "body", "br", "caption", "dd", "details",
        "dir", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1",
        "h2", "h3", "h4", "h5", "h6", "header", "hr", "html", "li", "main", "nav", "ol", "option",
        "p", "pre", "section", "summary", "table", "tbody", "tfoot", "thead", "tr", "ul",
    }
)  # fmt: skip
_CELLS = frozenset({"td", "th"})


def read_html(data: bytes, max_chars: int) -> RawDocument:
    """The page as one page of text, or ReadError. `max_chars` is the most text it may hold."""
    try:
        source = data.decode("utf-8-sig")
        parser = _Text(max_chars)
        parser.feed(source)
        parser.close()
    except ReadError:
        raise
    except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
        raise ReadError("damaged_file") from None
    text = parser.text()
    if not text.strip():
        raise ReadError("empty_document")
    words = [
        Word(m[0], m.start(), m.end(), (0.0, 0.0, 0.0, 0.0), 1.0) for m in re.finditer(r"\S+", text)
    ]
    return RawDocument([Page(1, text, words, False, "en")])


class _Text(HTMLParser):
    def __init__(self, max_chars: int):
        # convert_charrefs: "&amp;" and "&#8377;" arrive as the characters they stand for.
        super().__init__(convert_charrefs=True)
        self._max = max_chars
        self._size = 0
        self._hidden = 0  # how many hidden tags we are inside
        self._lines: list[str] = []
        self._cells: list[list[str]] = [[]]  # the line being made: its cells, each in pieces

    def handle_starttag(self, tag, attrs):
        if tag in _HIDDEN:
            self._hidden += 1
        elif tag in _BLOCKS:
            self._end_line()
        elif tag in _CELLS:
            self._cells.append([])

    def handle_endtag(self, tag):
        if tag in _HIDDEN:
            self._hidden = max(0, self._hidden - 1)
        elif tag in _BLOCKS:
            self._end_line()

    def handle_data(self, data):
        if self._hidden:
            return
        self._size += len(data)
        if self._size > self._max * 2:
            # Spaces and tags make the raw text longer than the text we keep, so the check on
            # what is kept is made again when it is joined. This one only stops a huge page early.
            raise ReadError("too_large")
        self._cells[-1].append(data)

    # A comment, a declaration (<!DOCTYPE ...>, with any entity it declares), a processing
    # instruction and unknown markup are all dropped: the base class does nothing with them.

    def _end_line(self) -> None:
        cells = [" ".join("".join(cell).split()) for cell in self._cells]
        self._cells = [[]]
        if line := CELL_GAP.join(cell for cell in cells if cell):
            self._lines.append(line)

    def text(self) -> str:
        self._end_line()
        text = "\n".join(self._lines)
        if len(text) > self._max:
            raise ReadError("too_large")
        return text
