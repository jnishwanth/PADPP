"""A cheap look at a PDF before the full reader parses it.

A PDF a few kilobytes long can hold a page that costs gigabytes to read, because its text is
compressed and can be drawn again and again. Any check of ours can be got round by a cleverer
file, so these checks only turn away the obvious ones early and with a clear code. What stops
the rest is `sandbox.py`, which reads each PDF in a process with a time limit and a memory
ceiling.

Checks, cheapest first. Any of them refuses with `too_large`, except a reference that never
ends, which is `damaged_file`. None builds a text page or runs pdfminer's layout analysis.

1. The page count, before any page is looked at.
2. What the page costs to draw, in bytes of content: its own decompressed content, plus each
   form it draws, as often as it draws it, and the forms inside those, counted by
   multiplying. Measured a chunk at a time and stopped at the limit, so a 400 MB string is
   never held. A form drawn 4,000 times costs 4,000 times its size, though it is stored once.
3. How many objects the page draws. pdfium merges text drawn on top of other text but pdfminer
   keeps every piece.
4. How many characters pdfium finds, only on a page that draws no forms. Counting builds the
   whole text page, which for a page with forms can take gigabytes.
"""

import io
import re
import zlib

import pypdfium2
import pypdfium2.raw
from pdfminer.ascii85 import ascii85decode, asciihexdecode
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import (
    LITERALS_ASCII85_DECODE,
    LITERALS_ASCIIHEX_DECODE,
    LITERALS_FLATE_DECODE,
    PDFObjRef,
    PDFStream,
)

from padpp.readers.base import ReadError
from padpp.readers.limits import Limits
from padpp.readers.quiet import silence_pdf_loggers

_CHUNK = 64 * 1024
# A page is made of a few streams. Thousands means someone is making work for us.
_MAX_STREAMS = 1_000
# A reference to a reference to a reference. Real files have one or two hops.
_MAX_HOPS = 16
_TEXT_FILTERS = {
    **dict.fromkeys(LITERALS_ASCII85_DECODE, ascii85decode),
    **dict.fromkeys(LITERALS_ASCIIHEX_DECODE, asciihexdecode),
}
# `/Name Do` draws a form or an image. A name is made of anything but spaces and delimiters,
# and #41 stands for the letter A.
_NAME = rb"(?:[^\s/<>\[\]()%{}]|#[0-9A-Fa-f]{2})+"
_DRAWS = re.compile(rb"/(" + _NAME + rb")\s*Do(?![^\s/<>\[\]()%{}])")
_ESCAPE = re.compile(rb"#([0-9A-Fa-f]{2})")

silence_pdf_loggers()


def check_pdf(data: bytes, limits: Limits) -> None:
    """Raise ReadError if the PDF has too many pages, or a page that is too big to read."""
    try:
        pdf = pypdfium2.PdfDocument(data)
    except pypdfium2.PdfiumError as error:
        # The library's message is dropped: it may quote the file.
        locked = error.err_code == pypdfium2.raw.FPDF_ERR_PASSWORD
        raise ReadError("password_protected" if locked else "damaged_file") from None
    except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
        raise ReadError("damaged_file") from None
    try:
        if len(pdf) > limits.max_pages:
            raise ReadError("too_many_pages")
        draws_forms = _page_costs(data, limits)
        for number, page in enumerate(pdf):
            if pypdfium2.raw.FPDFPage_CountObjects(page.raw) > limits.max_page_objects:
                raise ReadError("too_large")
            # If the two parsers disagree about the pages, assume forms and do not count.
            has_forms = draws_forms[number] if number < len(draws_forms) else True
            if not has_forms and page.get_textpage().count_chars() > limits.max_page_chars:
                raise ReadError("too_large")
    except ReadError:
        raise
    except Exception:  # noqa: BLE001
        raise ReadError("damaged_file") from None
    finally:
        pdf.close()


def _page_costs(data: bytes, limits: Limits) -> list[bool]:
    """Check what each page costs to draw. For each page, whether it draws any form."""
    document = PDFDocument(PDFParser(io.BytesIO(data)))
    drawn = []
    for number, page in enumerate(PDFPage.create_pages(document)):
        if number >= limits.max_pages:
            break
        drawn.append(_Page(limits.max_page_bytes).measure(page))
    return drawn


class _Page:
    """What one page costs, in bytes of content drawn."""

    def __init__(self, limit: int):
        self.limit = limit
        self.decoded = 0  # bytes held across the distinct streams looked at
        self.streams = 0
        self.cost: dict[int, int] = {}  # form's object number -> what one drawing of it costs
        self.drawing: set[int] = set()  # forms being measured now: one that draws itself is a loop

    def measure(self, page: PDFPage) -> bool:
        resources = _resolve(page.resources)
        total = drew_forms = 0
        for content in page.contents:
            cost, forms = self._stream(_resolve(content), resources)
            total += cost
            drew_forms += forms
            self._within(total)
        return bool(drew_forms)

    def _stream(self, stream: object, resources: object) -> tuple[int, int]:
        """(its cost with every form it draws, how many forms it draws directly)."""
        self.streams += 1
        if self.streams > _MAX_STREAMS or not isinstance(stream, PDFStream):
            raise ReadError("too_large")
        content = self._decode(stream)
        total = len(content)
        forms = 0
        for name, times in _count_draws(content).items():
            form = _form(resources, name)
            if form is not None:
                forms += times
                total += times * self._form_cost(form, resources)
                self._within(total)
        return total, forms

    def _form_cost(self, form: PDFStream, inherited: object) -> int:
        key = form.objid
        if key in self.cost:
            return self.cost[key]
        if key in self.drawing:
            raise ReadError("too_large")  # a form that draws itself, directly or not
        self.drawing.add(key)
        # A form without resources of its own uses those of the page that draws it.
        own = _resolve(form.get("Resources"))
        cost, _ = self._stream(form, own if isinstance(own, dict) else inherited)
        self.drawing.discard(key)
        self.cost[key] = cost
        return cost

    def _within(self, total: int) -> None:
        if total > self.limit:
            raise ReadError("too_large")

    def _decode(self, stream: PDFStream) -> bytes:
        raw = stream.rawdata
        if raw is None:
            raise ReadError("too_large")
        if stream.decipher:
            # An encrypted file has to be decrypted before it can be measured.
            raw = stream.decipher(stream.objid, stream.genno, raw, stream.attrs)
        names = [name for name, _ in stream.get_filters()]
        # ASCII85 and hex only spell the bytes in text, so they never grow them: decode them,
        # then measure the deflate that is usually under them. Anything else is not measured.
        while names and names[0] in _TEXT_FILTERS:
            raw = _TEXT_FILTERS[names.pop(0)](raw)
        if not names:
            data = raw
        elif len(names) == 1 and names[0] in LITERALS_FLATE_DECODE:
            data = self._inflate(raw)
        else:
            raise ReadError("too_large")  # no cheap way to measure it, so it is not read
        self.decoded += len(data)
        self._within(self.decoded)
        return data

    def _inflate(self, raw: bytes) -> bytes:
        unpacker = zlib.decompressobj()
        parts: list[bytes] = []
        size = 0
        for start in range(0, len(raw), _CHUNK):
            chunk = raw[start : start + _CHUNK]
            while chunk:
                try:
                    # Never more than a byte past what is left, so memory stays near the limit.
                    out = unpacker.decompress(chunk, self.limit - size + 1)
                except zlib.error:
                    # pdfminer keeps what it could read of a damaged stream, so we use the same.
                    return b"".join(parts)
                parts.append(out)
                size += len(out)
                self._within(size)
                chunk = unpacker.unconsumed_tail
        return b"".join(parts)


def _count_draws(content: bytes) -> dict[str, int]:
    counts: dict[str, int] = {}
    for found in _DRAWS.finditer(content):
        name = _ESCAPE.sub(lambda m: bytes([int(m[1], 16)]), found[1]).decode("latin-1")
        counts[name] = counts.get(name, 0) + 1
    return counts


def _form(resources: object, name: str) -> PDFStream | None:
    """The form XObject with this name, or None for an image or a name that is not there."""
    if not isinstance(resources, dict):
        return None
    objects = _resolve(resources.get("XObject"))
    if not isinstance(objects, dict) or name not in objects:
        return None
    found = _resolve(objects[name])
    if isinstance(found, PDFStream) and getattr(found.get("Subtype"), "name", None) == "Form":
        return found
    return None


def _resolve(obj: object) -> object:
    """Follow references to the object. A reference that leads back to itself never ends, and
    pdfminer's own `resolve1` would wait for it for ever."""
    seen: set[int] = set()
    while isinstance(obj, PDFObjRef):
        if obj.objid in seen or len(seen) >= _MAX_HOPS:
            raise ReadError("damaged_file")
        seen.add(obj.objid)
        obj = obj.resolve()
    return obj
