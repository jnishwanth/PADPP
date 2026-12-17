"""The plain data shared by the whole service. Later tasks add to this file."""

from collections.abc import Iterator
from dataclasses import dataclass
from enum import IntEnum, StrEnum


class DocType(StrEnum):
    EB_BILL = "EB_BILL"
    SALE_DEED = "SALE_DEED"
    STRUCTURED_DATA = "STRUCTURED_DATA"
    PUBLIC_NOTICE = "PUBLIC_NOTICE"
    # None of the above: the local model named its kind and read its fields (generic.py).
    GENERIC = "GENERIC"
    UNKNOWN = "UNKNOWN"


class Sensitivity(IntEnum):
    """Ordered, so `max()` of two levels is the stricter one. Write it with `str(level)`, which gives the name, not the number."""

    PUBLIC = 0
    INTERNAL = 1
    CONFIDENTIAL = 2
    RESTRICTED = 3

    def __str__(self) -> str:
        # An IntEnum prints as its number. The reply and the database show the name.
        return self.name

    def __format__(self, spec: str) -> str:
        return format(self.name, spec)

    @classmethod
    def from_name(cls, name: str) -> "Sensitivity":
        """The level written by `str()`. An unknown name raises ValueError."""
        try:
            return cls[name]
        except KeyError:
            raise ValueError("unknown sensitivity level") from None


class Kind(StrEnum):
    PERSON = "PERSON"
    ADDRESS = "ADDRESS"
    PLACE = "PLACE"
    AADHAAR = "AADHAAR"
    PAN = "PAN"
    GSTIN = "GSTIN"
    IFSC = "IFSC"
    PHONE = "PHONE"
    EMAIL = "EMAIL"
    PINCODE = "PINCODE"
    CONSUMER_NO = "CONSUMER_NO"
    METER_NO = "METER_NO"
    SURVEY_NO = "SURVEY_NO"
    PLOT_NO = "PLOT_NO"
    EXTENT = "EXTENT"
    AMOUNT = "AMOUNT"
    NUMBER = "NUMBER"
    CODE = "CODE"


class Source(StrEnum):
    """Which part of the service produced a value."""

    deterministic = "deterministic"
    ocr_rule = "ocr_rule"
    llm = "llm"
    local_model = "local_model"


@dataclass(frozen=True)
class Finding:
    """One personal value found in a text: where it sits, what it is, who found it, how sure."""

    kind: Kind
    start: int
    end: int
    layer: Source
    score: float


# ---- What the rules produce ----


@dataclass(frozen=True)
class Field:
    """One value a document type's rules read, with how far to trust it.

    `needs_review` asks a person to look. `kind` is set only for personal values, so that the
    privacy steps know to hide them. `free_text` is for a value that has no one kind but may
    hold personal values inside it (a boundary: "Plot 4 belonging to Sri. Mani"): the privacy
    steps keep its wording and hide only what they find inside.
    """

    value: object
    confidence: float
    source: Source
    kind: Kind | None = None
    needs_review: bool = False
    free_text: bool = False


@dataclass(frozen=True)
class Issue:
    """A check that failed: its code, and the fields whose values it puts in doubt."""

    code: str
    fields: tuple[str, ...]


# ---- What the readers produce ----


@dataclass(frozen=True)
class Word:
    """One word of a page's text. `text[start:end]` of the page is exactly this word.

    The box is (left, top, right, bottom) in points, measured from the top left of the page,
    so that a later step can black out the word in a picture. A Word file has no page, so its
    words get an empty box (0, 0, 0, 0). The confidence is 1.0 for a text layer and the
    engine's own figure for OCR.
    """

    text: str
    start: int
    end: int
    box: tuple[float, float, float, float]
    confidence: float


@dataclass
class Page:
    number: int  # from 1
    text: str
    words: list[Word]
    is_scan: bool  # True when the page has no text layer and still needs OCR
    language: str = "en"


@dataclass
class Table:
    """A spreadsheet. Every cell is text with no tab or line break in it, so that the table's
    text has a cell at a known place. `truncated` is True when rows beyond the limit were left out.
    `other_sheets_ignored` is True when a workbook had more than one sheet: only the first is read."""

    columns: list[str]
    rows: list[list[str]]
    truncated: bool = False
    other_sheets_ignored: bool = False

    def text(self) -> str:
        return "\n".join("\t".join(row) for row in [self.columns, *self.rows])

    def cell_spans(self, offset: int = 0) -> Iterator[tuple[int, int, int, int]]:
        """(row, column, start, end) of every cell in `text()`, as placed from `offset`. Row 0
        is the headings."""
        at = offset
        for number, row in enumerate([self.columns, *self.rows]):
            for column, cell in enumerate(row):
                yield number, column, at, at + len(cell)
                at += len(cell) + 1  # the tab, or the line break after the last cell


@dataclass
class RawDocument:
    pages: list[Page]
    table: Table | None = None

    @property
    def text(self) -> str:
        """All the text, pages and table in order, so the privacy steps never miss a part."""
        parts = [page.text for page in self.pages if page.text]
        if self.table:
            parts.append(self.table.text())
        return "\n\n".join(parts)

    @property
    def table_offset(self) -> int:
        """Where the table's text starts in `text`."""
        before = [page.text for page in self.pages if page.text]
        return len("\n\n".join(before)) + (2 if before else 0)
