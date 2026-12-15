"""A file of bytes becomes a RawDocument, or a ReadError with a code and nothing else."""

import importlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from padpp.models import Page, RawDocument
from padpp.readers.base import OcrEngine, PdfReader, ReadError
from padpp.readers.docx import read_docx
from padpp.readers.layout import build_page
from padpp.readers.pdf_guard import check_pdf
from padpp.readers.sniff import sniff

# A page with fewer letters and digits than this has no text layer worth reading: it is a
# picture of a page, and Task 15 will OCR it.
MIN_CHARACTERS = 20

__all__ = ["Limits", "ReadError", "Tools", "load_tools", "read_document"]


@dataclass(frozen=True)
class Limits:
    """The one place the limits live. Settings may replace them by building their own Tools."""

    max_bytes: int = 20 * 1024 * 1024
    max_pages: int = 30
    # Characters on one PDF page. A full page of small print is about 6,000.
    max_page_chars: int = 20_000
    # What a Word file may unpack to. Far above any real one.
    max_unpacked_bytes: int = 100 * 1024 * 1024


@dataclass(frozen=True)
class Tools:
    pdf_reader: PdfReader
    ocr_engine: OcrEngine | None
    limits: Limits = Limits()


def load_tools(path: Path, limits: Limits = Limits()) -> Tools:
    """The readers named in config/tools.yaml."""
    config = yaml.safe_load(path.read_text("utf-8"))
    name = config["pdf_reader"]
    if not re.fullmatch(r"[a-z0-9_]+", str(name)):
        raise ValueError("pdf_reader must be a plain name")
    reader = importlib.import_module(f"padpp.readers.pdf_{name}").Reader(max_pages=limits.max_pages)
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
    # Spreadsheets arrive in Task 17 and pictures in Task 15.
    raise ReadError("unsupported_type")


def _read_pdf(data: bytes, tools: Tools) -> RawDocument:
    check_pdf(data, tools.limits.max_pages, tools.limits.max_page_chars)
    try:
        sheets = tools.pdf_reader.read_words(data)
    except ReadError:
        raise
    except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
        raise ReadError("damaged_file") from None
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
