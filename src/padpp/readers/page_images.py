"""Turns a scanned PDF or a picture into grey pixels, in a process of its own.

Opening an uploaded picture or drawing a PDF page is where a hostile file does its harm: a
header that claims 100,000 dots by 100,000, a page 190 inches wide, a compressed picture that
unpacks to gigabytes. So this runs under the same watch as the PDF reader (readers/sandbox.py):
a fresh `spawn` process with a time limit and a memory ceiling, answering in bytes we check, never
in pickle.

Two more checks sit in front of that. The number of dots is read from the header and compared
with `Limits.max_page_pixels` before a single dot is unpacked, and the page count is compared
with `Limits.max_pages` before any page is drawn.

OCR itself (reading words from these pixels) happens in the service, not here. It gets an array
of known, capped size from a model we pin, and the job's own time limit covers it.
"""

import io
import json
import multiprocessing
import os
import struct
import zlib
from dataclasses import dataclass
from multiprocessing.connection import Connection

import numpy as np

from padpp.readers.base import ReadError
from padpp.readers.limits import Limits
from padpp.readers.quiet import silence_pdf_loggers, silence_this_process
from padpp.readers.sandbox import Watch, kill, limit_the_child

# How finely a PDF page is drawn. OCR reads small print better at 300 than at 200.
DPI = 300

# Messages from the child. A page is "P", its width and height, then its dots packed by zlib.
# "E" ends the list of pages, and "{" starts an error: `{"error": "<code>"}`.
_PAGE, _END, _ERROR = b"P", b"E", b"{"
_SIZE = struct.Struct(">II")
# A code the child may send. Anything else is a damaged file, as for the PDF reader.
_CODES = frozenset({"damaged_file", "too_large", "too_many_pages", "unsupported_type"})


@dataclass(frozen=True)
class Rendered:
    """One page as grey dots, packed so that a few of them in memory cost little."""

    width: int
    height: int
    packed: bytes

    def pixels(self) -> np.ndarray:
        """The page as an array of rows, 0 black to 255 white."""
        unpacker = zlib.decompressobj()
        try:
            raw = unpacker.decompress(self.packed, self.width * self.height)
        except zlib.error:
            raise ReadError("damaged_file") from None
        if len(raw) != self.width * self.height or unpacker.unconsumed_tail:
            raise ReadError("damaged_file")
        return np.frombuffer(raw, np.uint8).reshape(self.height, self.width)


def render_pages(
    data: bytes, kind: str, limits: Limits, only: list[int] | None = None
) -> list[Rendered]:
    """The pages of a PDF (`kind` "pdf"; `only` lists the page indexes to draw, from 0) or the
    pages of a TIFF (`kind` "tiff": every frame is a page), or the one page of any other picture,
    or ReadError."""
    silence_pdf_loggers()
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    child = context.Process(
        target=_work, args=(sender, data, kind, limits, only, os.getpid()), daemon=True
    )
    child.start()
    sender.close()  # the parent's copy, so that a dead child shows as a closed pipe
    try:
        expected = 1 if kind not in ("pdf", "tiff") else None if only is None else len(only)
        return _collect(Watch(child, limits), receiver, limits, expected)
    finally:
        kill(child)
        receiver.close()


def _collect(
    watch: Watch, pipe: Connection, limits: Limits, expected: int | None
) -> list[Rendered]:
    """The pages the child sends, up to its end marker. `expected` is how many were asked for,
    when that is known: a child that sends fewer has not done what it was asked."""
    pages: list[Rendered] = []
    held = 0  # bytes of the packed pages so far
    while True:
        # A packed page is at most as large as its dots, with a little for zlib's own wrapping.
        message = watch.message(pipe, limits.max_page_pixels + 1024)
        kind, body = message[:1], message[1:]
        if kind == _END:
            if expected is not None and len(pages) != expected:
                raise ReadError("damaged_file")
            return pages
        if kind != _PAGE or len(pages) >= limits.max_pages:
            raise ReadError(_error_code(message) if kind == _ERROR else "damaged_file")
        held += len(body)
        if held > limits.max_drawn_bytes:
            raise ReadError("too_large")
        pages.append(_page(body, limits))


def _error_code(message: bytes) -> str:
    # The child's own words are never passed on: only a code we know.
    try:
        code = json.loads(message).get("error")
    except (ValueError, AttributeError):
        return "damaged_file"
    return code if isinstance(code, str) and code in _CODES else "damaged_file"


def _page(body: bytes, limits: Limits) -> Rendered:
    if len(body) < _SIZE.size:
        raise ReadError("damaged_file")
    width, height = _SIZE.unpack_from(body)
    if width < 1 or height < 1 or width * height > limits.max_page_pixels:
        raise ReadError("too_large")
    return Rendered(width, height, body[_SIZE.size :])


# ---- The child ----


def _work(
    pipe: Connection, data: bytes, kind: str, limits: Limits, only: list[int] | None, parent: int
) -> None:
    silence_this_process()
    limit_the_child(parent, limits)
    try:
        if kind == "pdf":
            pages = _pdf_pages(data, limits, only)
        elif kind == "tiff":
            pages = _tiff_pages(data, limits)
        else:
            pages = [_picture(data, limits)]
        for image in pages:
            height, width = image.shape
            pipe.send_bytes(_PAGE + _SIZE.pack(width, height) + zlib.compress(image.tobytes(), 1))
            del image
        pipe.send_bytes(_END)
    except ReadError as error:
        pipe.send_bytes(json.dumps({"error": error.code}).encode())
    except MemoryError:
        pipe.send_bytes(
            json.dumps({"error": "too_large"}).encode()
        )  # the address-space limit was reached
    except Exception:  # noqa: BLE001 - whatever the library raised, only a code leaves
        pipe.send_bytes(json.dumps({"error": "damaged_file"}).encode())


def _pdf_pages(data: bytes, limits: Limits, only: list[int] | None):
    """Each wanted page, drawn one at a time so that only one is in memory."""
    import pypdfium2

    pdf = pypdfium2.PdfDocument(data)
    if len(pdf) > limits.max_pages:
        raise ReadError("too_many_pages")
    for index in range(len(pdf)) if only is None else only:
        page = pdf[index]
        scale = DPI / 72
        width, height = page.get_size()
        # Before it is drawn: a page 200 inches across would be 3.6 thousand million dots.
        if round(width * scale + 1) * round(height * scale + 1) > limits.max_page_pixels:
            raise ReadError("too_large")
        image = page.render(scale=scale, grayscale=True).to_numpy()
        yield image.reshape(image.shape[:2])


def _picture(data: bytes, limits: Limits) -> np.ndarray:
    from PIL import Image

    # Our check comes first. Pillow's own limit only warns, and only at 89 million dots.
    Image.MAX_IMAGE_PIXELS = None
    picture = Image.open(io.BytesIO(data))
    width, height = picture.size  # read from the header: nothing is unpacked yet
    if width * height > limits.max_page_pixels:
        raise ReadError("too_large")
    picture.seek(0)  # the first picture of a file that holds several
    return _flat(picture)


def _tiff_pages(data: bytes, limits: Limits):
    """Each frame of a TIFF as grey dots, one at a time so that only one is in memory. The count
    is checked first, reading only the frames' headers, and each frame's size before it is
    unpacked."""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    picture = Image.open(io.BytesIO(data))
    count = 1
    while count <= limits.max_pages:  # one more than the limit is enough to know it is too many
        try:
            picture.seek(count)
        except EOFError:
            break
        count += 1
    if count > limits.max_pages:
        raise ReadError("too_many_pages")
    for index in range(count):
        picture.seek(index)
        width, height = picture.size
        if width * height > limits.max_page_pixels:
            raise ReadError("too_large")
        yield _flat(picture)


def _flat(picture) -> np.ndarray:
    """The picture (or the frame now showing) as rows of 8-bit grey."""
    from PIL import Image

    if "A" in picture.getbands() or "transparency" in picture.info:
        # A cut-out picture has no colour where it is clear, which would read as black.
        picture = picture.convert("RGBA")
        white = Image.new("RGBA", picture.size, "white")
        picture = Image.alpha_composite(white, picture)
    return np.asarray(_grey(picture))


def _grey(picture):
    """The picture as 8-bit grey, 0 black to 255 white.

    `convert("L")` clips a dot to 255 when it is larger, so a 16-bit grey picture (dots to 65,535)
    came out white wherever it was not nearly black: a blank page. So a picture of more than 8
    bits is scaled down first.
    """
    from PIL import Image

    if picture.mode.startswith("I;16"):
        return Image.fromarray(
            (np.asarray(picture, dtype=np.float32) / 257).round().astype(np.uint8)
        )
    if picture.mode in ("I", "F"):
        # No fixed top to measure against, so the darkest dot is black and the lightest white.
        dots = np.asarray(picture, dtype=np.float64)
        low, high = dots.min(), dots.max()
        if high <= low:
            return Image.new("L", picture.size, 255)  # nothing to tell apart: a blank page
        return Image.fromarray(((dots - low) * 255 / (high - low)).round().astype(np.uint8))
    return picture.convert("L")
