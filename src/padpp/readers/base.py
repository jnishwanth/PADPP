"""The small shapes every reader shares.

A reader returns only words with positions. `layout.build_page` turns them into text, so the
rules behave the same for a PDF, a scan and (later) any other source.
"""

from dataclasses import dataclass
from typing import Any, Protocol


class ReadError(Exception):
    """A file that cannot be read. The message is the code and nothing else.

    A file name, a value or a library's own message could hold a person's details, so none of
    them may end up here, and the code is all that gets logged or shown.
    """

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class RawWord:
    # The box is (left, top, right, bottom) in points, from the top left of the page.
    text: str
    box: tuple[float, float, float, float]
    confidence: float


@dataclass(frozen=True)
class PageWords:
    width: float
    height: float
    words: list[RawWord]


class PdfReader(Protocol):
    name: str

    def read_words(self, data: bytes) -> list[PageWords]:
        """The words of every page. Raises ReadError("damaged_file") or
        ReadError("password_protected") when it cannot."""
        ...


class OcrEngine(Protocol):
    """An engine that reads the words of a picture. readers/ocr_rapidocr.py is the one in use."""

    name: str
    languages: frozenset[str]

    def read_words(self, image: Any, language: str) -> PageWords: ...
