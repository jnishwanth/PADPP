"""A cheap look at a PDF before the full reader parses it.

A PDF a few kilobytes long can hold a page that costs gigabytes to read, because its text is
compressed. Three checks run, cheapest first, and any of them refuses the file with
`too_large`. None builds a text page or runs pdfminer's layout analysis.

1. How much content the page has once decompressed (its content streams, and the forms it
   draws). Measured a chunk at a time and stopped at the limit, so a 400 MB string is never
   held. pdfium's own character count cannot be used first: it builds the whole text page
   before counting.
2. How many objects the page draws. pdfium merges text drawn on top of other text, but pdfminer
   keeps every piece, so 200,000 pieces on one spot read as 9 characters to pdfium. The object
   count sees each piece.
3. How many characters pdfium finds, which by now costs little.

The file's page count is checked first, before any page is looked at.
"""

import io
import zlib
from itertools import islice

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
    PDFStream,
    resolve1,
)

from padpp.readers.base import ReadError
from padpp.readers.limits import Limits

_CHUNK = 64 * 1024
# A page is made of a few streams. Thousands means someone is making work for us.
_MAX_STREAMS = 1_000
_MAX_FORM_DEPTH = 8
_TEXT_FILTERS = {
    **dict.fromkeys(LITERALS_ASCII85_DECODE, ascii85decode),
    **dict.fromkeys(LITERALS_ASCIIHEX_DECODE, asciihexdecode),
}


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
        _check_content_size(data, limits)
        for page in pdf:
            if pypdfium2.raw.FPDFPage_CountObjects(page.raw) > limits.max_page_objects:
                raise ReadError("too_large")
            if page.get_textpage().count_chars() > limits.max_page_chars:
                raise ReadError("too_large")
    except ReadError:
        raise
    except Exception:  # noqa: BLE001
        raise ReadError("damaged_file") from None
    finally:
        pdf.close()


def _check_content_size(data: bytes, limits: Limits) -> None:
    document = PDFDocument(PDFParser(io.BytesIO(data)))
    for page in islice(PDFPage.create_pages(document), limits.max_pages):
        budget = _Budget(limits.max_page_bytes)
        for content in page.contents:
            budget.take(resolve1(content))
        _forms(page.resources, budget, set(), 0)


class _Budget:
    """What one page may still decompress to."""

    def __init__(self, left: int):
        self.left = left
        self.streams = 0

    def take(self, stream: object) -> None:
        self.streams += 1
        if self.streams > _MAX_STREAMS or not isinstance(stream, PDFStream):
            raise ReadError("too_large")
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
            self._spend(len(raw))
        elif len(names) == 1 and names[0] in LITERALS_FLATE_DECODE:
            self._inflate(raw)
        else:
            # No cheap way to measure it, so it is not read.
            raise ReadError("too_large")

    def _spend(self, size: int) -> None:
        self.left -= size
        if self.left < 0:
            raise ReadError("too_large")

    def _inflate(self, raw: bytes) -> None:
        unpacker = zlib.decompressobj()
        for start in range(0, len(raw), _CHUNK):
            chunk = raw[start : start + _CHUNK]
            while chunk:
                try:
                    # Never more than one byte past what is left, so memory stays near the limit.
                    out = unpacker.decompress(chunk, self.left + 1)
                except zlib.error:
                    # pdfminer keeps what it could read of a damaged stream, so we count the same.
                    return
                self._spend(len(out))
                chunk = unpacker.unconsumed_tail


def _forms(resources: object, budget: _Budget, seen: set[int], depth: int) -> None:
    """Measure each form XObject the resources hold, and the forms inside those."""
    resources = resolve1(resources)
    if not isinstance(resources, dict):
        return
    objects = resolve1(resources.get("XObject"))
    if not isinstance(objects, dict):
        return
    for entry in objects.values():
        form = resolve1(entry)
        if not isinstance(form, PDFStream) or form.get("Subtype") is None:
            continue
        if getattr(form.get("Subtype"), "name", None) != "Form" or form.objid in seen:
            continue
        if depth >= _MAX_FORM_DEPTH:
            raise ReadError("too_large")
        seen.add(form.objid)
        budget.take(form)
        _forms(form.get("Resources"), budget, seen, depth + 1)
