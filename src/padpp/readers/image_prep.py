"""Getting a scanned page ready for OCR: straightening it, and turning it upright.

A scanner or a phone camera leaves a page a little crooked, or lying on its side. OCR reads a
page line by line, so a crooked page loses words at the line ends and a sideways page is
unreadable. This file puts the page right before it is read.

Straightening needs no OCR. Rows of text are dark, and the gaps between rows are white. When
the page is level, each row of dots is either mostly text or mostly gap, so the total ink in
each row swings far up and down. When it leans, every row cuts through two lines and the
totals blur into each other. So we try each lean in turn and keep the one where the swing is
greatest.
"""

import numpy as np
from PIL import Image, ImageFilter

from padpp.readers.base import OcrEngine, PageWords

# The leans tried, in degrees, either way. A scan leans by a few degrees at most.
MAX_TILT = 5.0
TILT_STEP = 0.25
# The leans are tried on a small copy of the page, 800 dots along its longer side.
SMALL_SIDE = 800
# How much more the best lean must swing than no lean at all, or the page is left alone. On a
# page that is not lying right (sideways, blank, a photo), every lean swings about the same,
# and the "best" one would be chosen by chance.
MIN_GAIN = 1.15
# Below this average confidence a page may be lying on its side, so the other turns are tried.
SURE_ENOUGH = 0.8
# A word of at least this many letters whose box is taller than it is wide by this much was read
# down the page, not along it.
SIDEWAYS_MIN_LETTERS = 3
SIDEWAYS_RATIO = 1.5
# The most dots a page is read at: A4 at 300 dots per inch. A page the caps allow can have four
# times as many, and the memory that reading it takes grows with the dots.
A4_AT_300_DPI = 3508 * 2481
# Letters of text a page needs before its leans mean anything.
MIN_INK_ROWS = 5


def shrink(image: np.ndarray) -> np.ndarray:
    """The page, made smaller if it has more dots than A4 at 300 dots per inch, in the same
    shape. The same array is returned when it is not larger."""
    height, width = image.shape
    if height * width <= A4_AT_300_DPI:
        return image
    scale = (A4_AT_300_DPI / (height * width)) ** 0.5
    size = (max(1, int(width * scale)), max(1, int(height * scale)))
    # BOX averages the dots it covers, so thin strokes get fainter instead of vanishing.
    return np.asarray(Image.fromarray(image).resize(size, Image.Resampling.BOX))


def find_tilt(image: np.ndarray) -> float:
    """The angle in degrees, anticlockwise, to turn this grey page by to put its rows level.
    0 when it is level already, or when no angle is clearly better than none."""
    ink = _ink(image)
    if ink is None:
        return 0.0
    angles = np.arange(-MAX_TILT, MAX_TILT + TILT_STEP / 2, TILT_STEP)
    swing = [_swing(ink, float(angle)) for angle in angles]
    best = int(np.argmax(swing))
    level = swing[int(np.argmin(np.abs(angles)))]
    if level <= 0 or swing[best] < MIN_GAIN * level:
        return 0.0
    return float(angles[best])


def straighten(image: np.ndarray) -> np.ndarray:
    """The page with its rows level. The same array is returned when it needs no turning, and
    a new one, a little larger so that no corner is cut off, when it does."""
    angle = find_tilt(image)
    if angle == 0:
        return image
    turned = Image.fromarray(image).rotate(
        angle, Image.Resampling.BICUBIC, expand=True, fillcolor=255
    )
    return np.asarray(turned)


def _ink(image: np.ndarray) -> np.ndarray | None:
    """How dark each dot of a small copy is against what lies around it. Dark text is a lot,
    and an even shade across the page, which a scanner's lamp leaves, is nothing."""
    picture = Image.fromarray(image)
    scale = SMALL_SIDE / max(picture.size)
    if scale < 1:
        size = (max(1, round(picture.width * scale)), max(1, round(picture.height * scale)))
        # BOX averages the dots it covers, so thin strokes get fainter instead of vanishing.
        picture = picture.resize(size, Image.Resampling.BOX)
    around = picture.filter(ImageFilter.GaussianBlur(10))
    ink = np.clip(
        np.asarray(around, dtype=np.float32) - np.asarray(picture, dtype=np.float32), 0, None
    )
    return ink if (ink.sum(axis=1) > 0).sum() >= MIN_INK_ROWS else None


def _swing(ink: np.ndarray, angle: float) -> float:
    """How far the ink in each row varies when the page is turned by this angle."""
    turned = Image.fromarray(ink, mode="F").rotate(angle, Image.Resampling.BILINEAR)
    return float(np.var(np.asarray(turned).sum(axis=1)))


def upright(
    image: np.ndarray, engine: OcrEngine, language: str = "en", clean_up: bool = True
) -> np.ndarray:
    """The page turned a quarter, a half or three quarters if that is how it reads best."""
    return read_upright(image, engine, language, clean_up)[0]


def read_upright(
    image: np.ndarray, engine: OcrEngine, language: str, clean_up: bool
) -> tuple[np.ndarray, PageWords]:
    """The page as it should be read, and the words OCR read from it.

    It is read as it lies. Only when OCR is not sure of what it read (an average confidence
    under 0.8) is the page turned the other three ways, and the best reading is kept. Most
    pages are read once, and a sideways page three times more.

    A page on its side can read with a high confidence, because the engine turns each line it
    finds before it reads it. Its words then come out as tall boxes, so a page whose words are
    mostly tall is turned too.
    """
    best = _tried(image, engine, language, clean_up)
    if _average(best[1]) >= SURE_ENOUGH and not _sideways(best[1]):
        return best
    for quarter_turns in (1, 2, 3):
        turned = np.ascontiguousarray(np.rot90(image, quarter_turns))
        found = _tried(turned, engine, language, clean_up)
        if _better(found[1]) > _better(best[1]):
            best = found
    return best


def _tried(image, engine, language, clean_up):
    if clean_up:
        image = straighten(image)
    return image, engine.read_words(image, language)


def _sideways(page: PageWords) -> bool:
    long_words = [w for w in page.words if len(w.text) >= SIDEWAYS_MIN_LETTERS]
    tall = [w for w in long_words if (w.box[3] - w.box[1]) > SIDEWAYS_RATIO * (w.box[2] - w.box[0])]
    return bool(long_words) and len(tall) * 2 > len(long_words)


def _average(page: PageWords) -> float:
    return sum(w.confidence for w in page.words) / len(page.words) if page.words else 0.0


def _better(page: PageWords) -> tuple[bool, float]:
    """A page read along its lines beats one read down them, then more of the page read wins."""
    return (not _sideways(page), _worth(page))


def _worth(page: PageWords) -> float:
    """How much of a page was read, and how sure OCR was: each letter counts its word's
    confidence. A sideways page gives a few doubtful words, a right one gives a great many."""
    return sum(w.confidence * len(w.text) for w in page.words)
