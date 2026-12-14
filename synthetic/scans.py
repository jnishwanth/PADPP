"""Make a clean PDF look printed and scanned: tilted, blurred, unevenly lit, speckled, stamped."""

import io
from dataclasses import dataclass
from typing import Literal

import numpy as np
import pypdfium2
from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

Level = Literal["clean", "scan", "bad"]


@dataclass(frozen=True)
class _Damage:
    dpi: int  # dots per inch: how finely the page is scanned
    tilt: float  # degrees, either way
    blur: float  # in dots
    shade: float  # how much darker the dark side is, 0 to 1
    grain: float  # random change in each dot, out of 255
    specks: float  # share of dots that turn black
    quality: int  # JPEG quality, out of 100


LEVELS = {
    "scan": _Damage(dpi=200, tilt=1.2, blur=0.6, shade=0.10, grain=5, specks=0.0002, quality=60),
    "bad": _Damage(dpi=150, tilt=2.6, blur=1.0, shade=0.32, grain=16, specks=0.001, quality=35),
}


def damage(image: np.ndarray, level: Level, seed: int) -> np.ndarray:
    """Damage one grey page. The same seed always does the same damage."""
    if level == "clean":
        return image
    return np.asarray(Image.open(_scanned(image, LEVELS[level], seed)))


def _scanned(image: np.ndarray, how: _Damage, seed: int) -> io.BytesIO:
    """The damaged page as the JPEG a scanner would save."""
    rng = np.random.default_rng(seed)
    height, width = image.shape

    page = Image.fromarray(image)
    tilt = how.tilt * rng.choice([-1, 1])
    page = page.rotate(tilt, Image.Resampling.BICUBIC, fillcolor=255)
    page = page.filter(ImageFilter.GaussianBlur(how.blur))

    # Work in decimals and cut to 0-255 once at the end. Whole bytes wrap round past 255, which
    # turns the lightest dots black.
    dots = np.asarray(page, dtype=np.float32)
    dots = np.minimum(dots, _stamp_ring(rng, width, height))
    left, right = rng.permutation([1 - how.shade, 1.0])
    dots = dots * np.linspace(left, right, width, dtype=np.float32)
    dots = dots + rng.normal(0, how.grain, dots.shape)
    dots[rng.random(dots.shape) < how.specks] = 0

    file = io.BytesIO()
    Image.fromarray(dots.clip(0, 255).astype(np.uint8)).save(file, "JPEG", quality=how.quality)
    file.seek(0)
    return file


def _stamp_ring(rng: np.random.Generator, width: int, height: int) -> np.ndarray:
    """A round office stamp in pale ink: two rings, low on the page, with nothing written in it."""
    layer = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(layer)
    x, y = width * rng.uniform(0.55, 0.8), height * rng.uniform(0.6, 0.85)
    thickness = max(1, width // 500)
    for radius in (width * 0.085, width * 0.065):
        box = (x - radius, y - radius, x + radius, y + radius)
        draw.ellipse(box, outline=150, width=thickness)
    return np.asarray(layer, dtype=np.float32)


def scan(pdf: bytes, level: Literal["scan", "bad"], seed: int) -> bytes:
    """Print and scan a PDF: the result has one picture per page and no text in it."""
    how = LEVELS[level]
    file = io.BytesIO()
    canvas = Canvas(file, invariant=1)  # the same input always gives the same bytes
    for number, page in enumerate(pypdfium2.PdfDocument(pdf)):
        size = page.get_size()
        image = page.render(scale=how.dpi / 72, grayscale=True).to_numpy()
        # Each page gets its own damage, as it would on a scanner's glass. The JPEG goes in as it
        # is. Saving it as a JPEG again would lose more than the stated quality.
        picture = _scanned(image.reshape(image.shape[:2]), how, seed * 1000 + number)
        canvas.setPageSize(size)
        canvas.drawImage(ImageReader(picture), 0, 0, *size)
        canvas.showPage()
    canvas.save()
    return file.getvalue()
