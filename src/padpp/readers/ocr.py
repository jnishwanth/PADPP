"""Reading one scanned page with OCR, trying again when the engine fails.

OCR (optical character recognition) is reading text out of a picture. It can fail for reasons
that go away by themselves (memory pressure, a busy machine), so a failure is tried again,
three tries in all, with a longer wait each time. A refusal that has a code of its own (an
unsupported language, missing model files) would only come back, so it is passed on at once.
"""

from collections.abc import Callable

import numpy as np

from padpp.models import Page
from padpp.readers.base import OcrEngine, PageWords, ReadError
from padpp.readers.image_prep import read_upright, shrink
from padpp.readers.layout import build_page

TRIES = 3
FIRST_WAIT_SECONDS = 1.0  # then 2: each wait is twice the one before

LANGUAGE = "en"


class Retrying:
    """An engine that tries again. It is an OcrEngine itself, so `upright` can use it."""

    def __init__(self, engine: OcrEngine, sleep: Callable[[float], None]):
        self.engine, self.sleep = engine, sleep
        self.name, self.languages = engine.name, engine.languages

    def read_words(self, image: np.ndarray, language: str) -> PageWords:
        for attempt in range(TRIES):
            try:
                return self.engine.read_words(image, language)
            except ReadError:
                raise
            except Exception:  # noqa: BLE001 - a library may raise anything, and may quote the page
                if attempt == TRIES - 1:
                    # Not chained: the library's message may hold what it read.
                    raise ReadError("ocr_failed") from None
                self.sleep(FIRST_WAIT_SECONDS * 2**attempt)
        raise AssertionError("unreachable")  # the loop returns or raises


def read_scan_page(
    image: np.ndarray,
    number: int,
    engine: OcrEngine,
    sleep: Callable[[float], None],
    clean_up: bool,
) -> Page:
    """The text and word positions of one grey page. The positions are in dots of the page as
    it was read, which is the page after it was straightened and, if need be, turned."""
    _, words = read_upright(shrink(image), Retrying(engine, sleep), LANGUAGE, clean_up)
    return build_page(words, number, True, LANGUAGE)
