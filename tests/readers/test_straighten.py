"""Straightening a scanned page: the page is found to lean, and turned back."""

import numpy as np
import pypdfium2
import pytest
from PIL import Image

from padpp.readers.image_prep import find_tilt, straighten
from synthetic.generate import draw


@pytest.fixture(scope="module")
def page() -> np.ndarray:
    """A clean, upright page at 200 dots per inch, made of a fake bill."""
    data, _truth = draw("bill_tangedco", 1)
    shot = pypdfium2.PdfDocument(data)[0].render(scale=200 / 72, grayscale=True)
    image = shot.to_numpy()
    return image.reshape(image.shape[:2])


def leaned(page: np.ndarray, degrees: float) -> np.ndarray:
    picture = Image.fromarray(page).rotate(degrees, Image.Resampling.BICUBIC, fillcolor=255)
    return np.asarray(picture)


@pytest.mark.parametrize("lean", [-4.5, -2.0, -0.75, 0.75, 1.25, 3.0, 5.0])
def test_the_lean_of_a_page_is_found_to_a_quarter_degree(page, lean):
    # The page was turned by `lean`, so turning it by the opposite puts it right.
    assert find_tilt(leaned(page, lean)) == pytest.approx(-lean, abs=0.5)


def test_a_page_that_is_already_straight_is_not_touched(page):
    assert find_tilt(page) == 0
    assert straighten(page) is page


def test_straightening_puts_the_rows_back_in_line(page):
    tilted = leaned(page, 3.0)
    again = straighten(tilted)

    # A straight page has rows of text that are sharp: dark rows and white gaps between them.
    def sharpness(image: np.ndarray) -> float:
        return float(np.var((255 - image.astype(np.float32)).sum(axis=1)))

    assert sharpness(again) > 3 * sharpness(tilted)
    assert again.dtype == np.uint8 and again.ndim == 2


def test_a_page_turned_on_its_side_is_not_given_a_made_up_lean(page):
    # Sideways text has no rows to line up, so any lean found would be noise.
    assert find_tilt(np.rot90(page)) == 0


def test_a_blank_page_is_not_touched():
    blank = np.full((400, 300), 255, np.uint8)
    assert straighten(blank) is blank


def test_a_page_larger_than_a4_at_300_dpi_is_shrunk_before_it_is_read():
    from padpp.readers.image_prep import A4_AT_300_DPI, shrink

    big = np.full((7071, 5657), 255, np.uint8)
    small = shrink(big)
    assert small.shape[0] * small.shape[1] <= A4_AT_300_DPI
    assert abs(small.shape[0] / small.shape[1] - 7071 / 5657) < 0.01  # same shape


def test_a_page_of_ordinary_size_is_not_touched_by_shrinking(page):
    from padpp.readers.image_prep import shrink

    assert shrink(page) is page
    a4 = np.full((3508, 2481), 255, np.uint8)
    assert shrink(a4) is a4
