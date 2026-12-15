"""A file of bytes becomes a RawDocument, or a ReadError with a code and nothing else."""

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from padpp.models import Page, RawDocument
from padpp.readers.base import OcrEngine, PdfReader, ReadError
from padpp.readers.docx import read_docx
from padpp.readers.layout import build_page
from padpp.readers.limits import Limits
from padpp.readers.pdf_pdfplumber import Reader as PdfplumberReader
from padpp.readers.sandbox import read_pdf_words
from padpp.readers.sniff import sniff
from padpp.readers.tables import read_table

# A page with fewer letters and digits than this has no text layer worth reading: it is a
# picture of a page, and Task 15 will OCR it.
MIN_CHARACTERS = 20

__all__ = ["Limits", "ReadError", "Tools", "load_tools", "read_document"]


# Each name allowed in config/tools.yaml, and the class that reads PDFs under it. Written out, not
# found by importing a module named in the file, so that the file cannot make us import anything
# else and so that every import in the service can be read. A reader that loses a benchmark stays
# in benchmarks/candidates/ and is not listed here.
PDF_READERS = {"pdfplumber": PdfplumberReader}


@dataclass(frozen=True)
class Tools:
    pdf_reader: PdfReader
    ocr_engine: OcrEngine | None
    limits: Limits = field(default_factory=Limits)


def load_tools(path: Path, limits: Limits | None = None) -> Tools:
    """The readers named in config/tools.yaml."""
    limits = limits or Limits()
    config = yaml.safe_load(path.read_text("utf-8"))
    name = config["pdf_reader"]
    if not isinstance(name, str) or name not in PDF_READERS:
        raise ValueError("pdf_reader is not a reader we have")
    reader = PDF_READERS[name](max_pages=limits.max_pages)
    if config.get("ocr_engine") is not None:
        raise ValueError("ocr_engine is not available until Task 15")
    return Tools(reader, None, limits)


def read_document(data: bytes, tools: Tools) -> RawDocument:
    if not data:
        raise ReadError("empty_document")
    if len(data) > tools.limits.max_bytes:
        raise ReadError("too_large")
    kind = sniff(data)
    if kind == "pdf":
        return _read_pdf(data, tools)
    if kind == "docx":
        return read_docx(data, tools.limits.max_unpacked_bytes)
    if kind == "zip":
        raise ReadError("damaged_file")
    if kind in ("csv", "xlsx", "json"):
        return RawDocument(
            [], read_table(data, kind, max_unpacked_bytes=tools.limits.max_unpacked_bytes)
        )
    # Pictures arrive in Task 15.
    raise ReadError("unsupported_type")


def _read_pdf(data: bytes, tools: Tools) -> RawDocument:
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
    return RawDocument(pages)
