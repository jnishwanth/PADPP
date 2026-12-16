"""A file of bytes becomes a RawDocument, or a ReadError with a code and nothing else."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from padpp.models import Page, RawDocument
from padpp.readers.base import OcrEngine, PdfReader, ReadError
from padpp.readers.docx import read_docx
from padpp.readers.html import read_html
from padpp.readers.layout import build_page
from padpp.readers.limits import Limits
from padpp.readers.ocr import read_scan_page
from padpp.readers.ocr_rapidocr import Engine as RapidOcrEngine
from padpp.readers.page_images import render_pages
from padpp.readers.pdf_pdfplumber import Reader as PdfplumberReader
from padpp.readers.sandbox import read_pdf_words
from padpp.readers.sniff import sniff
from padpp.readers.tables import read_table

# A page with fewer letters and digits than this has no text layer worth reading: it is a
# picture of a page, and goes to OCR.
MIN_CHARACTERS = 20

__all__ = ["Limits", "ReadError", "Tools", "load_tools", "read_document"]


# Each name allowed in config/tools.yaml, and the class that reads PDFs under it. Written out, not
# found by importing a module named in the file, so that the file cannot make us import anything
# else and so that every import in the service can be read. A reader that loses a benchmark stays
# in benchmarks/candidates/ and is not listed here.
PDF_READERS = {"pdfplumber": PdfplumberReader}
# The same for OCR engines. Each is made with the folder its model files are in.
OCR_ENGINES = {"rapidocr": RapidOcrEngine}


@dataclass(frozen=True)
class Tools:
    pdf_reader: PdfReader
    ocr_engine: OcrEngine | None
    limits: Limits = field(default_factory=Limits)
    # Whether a scan is straightened before it is read. Set by the benchmark's result.
    ocr_clean_up: bool = True


def load_tools(
    path: Path, limits: Limits | None = None, models_folder: Path | None = None
) -> Tools:
    """The readers named in config/tools.yaml. OCR models are loaded from `models_folder`
    when the first scan is read."""
    limits = limits or Limits()
    config = yaml.safe_load(path.read_text("utf-8"))
    name = config["pdf_reader"]
    if not isinstance(name, str) or name not in PDF_READERS:
        raise ValueError("pdf_reader is not a reader we have")
    reader = PDF_READERS[name](max_pages=limits.max_pages)
    ocr_name = config.get("ocr_engine")
    if ocr_name is not None and (not isinstance(ocr_name, str) or ocr_name not in OCR_ENGINES):
        raise ValueError("ocr_engine is not an engine we have")
    engine = OCR_ENGINES[ocr_name](models_folder or Path("models")) if ocr_name else None
    clean_up = config.get("ocr_clean_up", True)
    if not isinstance(clean_up, bool):
        raise ValueError("ocr_clean_up must be true or false")  # noqa: TRY004 - same error as the other settings
    return Tools(reader, engine, limits, clean_up)


def read_document(
    data: bytes, tools: Tools, sleep: Callable[[float], None] = time.sleep
) -> RawDocument:
    """`sleep` is what OCR waits with between tries, so that a test need not really wait."""
    if not data:
        raise ReadError("empty_document")
    if len(data) > tools.limits.max_bytes:
        raise ReadError("too_large")
    kind = sniff(data)
    if kind == "pdf":
        return _read_pdf(data, tools, sleep)
    if kind == "docx":
        return read_docx(data, tools.limits.max_unpacked_bytes)
    if kind == "html":
        # No more text than the pages of a PDF may hold.
        return read_html(data, tools.limits.max_pages * tools.limits.max_page_chars)
    if kind == "zip":
        raise ReadError("damaged_file")
    if kind in ("csv", "xlsx", "json"):
        return RawDocument(
            [], read_table(data, kind, max_unpacked_bytes=tools.limits.max_unpacked_bytes)
        )
    if kind in ("png", "jpg", "tiff") and tools.ocr_engine is not None:
        drawn = render_pages(data, kind, tools.limits)  # a picture is one page, a TIFF has many
        return RawDocument(_ocr(drawn, list(range(1, len(drawn) + 1)), tools, sleep))
    raise ReadError("unsupported_type")


def _read_pdf(data: bytes, tools: Tools, sleep: Callable[[float], None]) -> RawDocument:
    sheets = read_pdf_words(tools.pdf_reader, data, tools.limits)
    if len(sheets) > tools.limits.max_pages:
        raise ReadError("too_many_pages")
    if not sheets:
        raise ReadError("empty_document")

    pages = []
    for number, words in enumerate(sheets, 1):
        page = build_page(words, number, False)
        if sum(c.isalnum() for c in page.text) < MIN_CHARACTERS:
            page = Page(number, "", [], True, page.language)
        pages.append(page)
    scans = [page.number for page in pages if page.is_scan]
    if scans and tools.ocr_engine is not None:
        drawn = render_pages(data, "pdf", tools.limits, only=[n - 1 for n in scans])
        for page in _ocr(drawn, scans, tools, sleep):
            pages[page.number - 1] = page
    return RawDocument(pages)


def _ocr(drawn: list, numbers: list[int], tools: Tools, sleep: Callable[[float], None]) -> list:
    """The OCR'd page for each drawn one. One page is in memory as pixels at a time."""
    pages = []
    for picture, number in zip(drawn, numbers, strict=True):
        page = read_scan_page(picture.pixels(), number, tools.ocr_engine, sleep, tools.ocr_clean_up)
        if sum(c.isalnum() for c in page.text) < MIN_CHARACTERS:
            page = Page(number, "", [], True, page.language)
        pages.append(page)
    return pages
