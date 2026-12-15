"""Turning a page upright: when OCR is unsure, or reads the lines of a page lying on its side."""

import numpy as np
import pytest

from padpp.readers.base import PageWords, RawWord
from padpp.readers.image_prep import read_upright, upright

# A page whose top-left dot says which way up it is: 0 is upright, then 1, 2, 3 quarter turns.
UPRIGHT = np.zeros((40, 60), np.uint8)
UPRIGHT[0, 0] = 255


def way(image: np.ndarray) -> int:
    """How many quarter turns from upright this image is."""
    return next(
        k
        for k in range(4)
        if np.rot90(UPRIGHT, k).shape == image.shape and (np.rot90(UPRIGHT, k) == image).all()
    )


class Fake:
    """Reads well only the page that has been turned by `right` quarters from how it was
    given. Otherwise it gives `wrong`."""

    name = "fake"
    languages = frozenset({"en"})

    def __init__(self, right: int, wrong: list[RawWord]):
        self.right, self.wrong, self.calls = right, wrong, 0

    def read_words(self, image, language):
        self.calls += 1
        if way(image) == self.right:
            words = [
                RawWord(w, (10, 10 + 30 * i, 90, 30 + 30 * i), 0.95)
                for i, w in enumerate(["alpha", "bravo", "charlie"])
            ]
        else:
            words = self.wrong
        return PageWords(float(image.shape[1]), float(image.shape[0]), words)


def sure_but_sideways() -> list[RawWord]:
    # Confident, and every word is taller than it is wide: its letters run down the page.
    return [
        RawWord(w, (10 + 30 * i, 10, 30 + 30 * i, 90), 0.97)
        for i, w in enumerate(["alpha", "bravo", "charlie"])
    ]


def unsure() -> list[RawWord]:
    return [RawWord("xqz", (10, 10, 90, 30), 0.3)]


def test_a_page_that_reads_well_is_read_once_and_not_turned():
    engine = Fake(right=0, wrong=[])
    image, words = read_upright(UPRIGHT, engine, "en", clean_up=False)
    assert engine.calls == 1 and way(image) == 0 and len(words.words) == 3


@pytest.mark.parametrize("quarters", [1, 2, 3])
def test_a_page_ocr_is_unsure_of_is_turned_until_it_reads(quarters):
    engine = Fake(right=quarters, wrong=unsure())
    image, words = read_upright(UPRIGHT, engine, "en", clean_up=False)
    assert way(image) == quarters and [w.text for w in words.words] == ["alpha", "bravo", "charlie"]
    assert engine.calls == 4


@pytest.mark.parametrize("quarters", [1, 3])
def test_a_sideways_page_is_turned_even_when_ocr_is_sure_of_what_it_read(quarters):
    # RapidOCR reads the lines of a page on its side with a confidence of 0.99.
    engine = Fake(right=quarters, wrong=sure_but_sideways())
    image, _ = read_upright(UPRIGHT, engine, "en", clean_up=False)
    assert way(image) == quarters


def test_upright_gives_back_the_image():
    engine = Fake(right=2, wrong=unsure())
    assert way(upright(UPRIGHT, engine, clean_up=False)) == 2
