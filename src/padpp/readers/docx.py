"""Reads a Word file. It has no page and no positions, so its words get empty boxes."""

import io
import re
import zipfile

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

from padpp.models import Page, RawDocument, Word
from padpp.readers.base import ReadError

# Between the cells of a row, as build_page puts between columns of a PDF.
CELL_GAP = "   "


def read_docx(data: bytes, max_unpacked_bytes: int) -> RawDocument:
    try:
        # A zip can be tiny and unpack to gigabytes, so the unpacked size is checked first.
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > max_unpacked_bytes:
                raise ReadError("damaged_file")
        document = docx.Document(io.BytesIO(data))
        lines = _lines(document)
    except ReadError:
        raise
    except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
        # The library's message may quote the document, so it is dropped.
        raise ReadError("damaged_file") from None

    text = "\n".join(lines)
    if not text.strip():
        raise ReadError("empty_document")
    words = [
        Word(m[0], m.start(), m.end(), (0.0, 0.0, 0.0, 0.0), 1.0) for m in re.finditer(r"\S+", text)
    ]
    return RawDocument([Page(1, text, words, False, "en")])


def _lines(document) -> list[str]:
    own = [s for s in document.sections]
    header = [line for s in own if not s.header.is_linked_to_previous for line in _block(s.header)]
    footer = [line for s in own if not s.footer.is_linked_to_previous for line in _block(s.footer)]
    return [line for line in header + _block(document) + footer if line.strip()]


def _block(container) -> list[str]:
    """The lines of a body, header or footer: a paragraph is a line, a table row is a line."""
    lines: list[str] = []
    for item in container.iter_inner_content():
        if isinstance(item, Paragraph):
            lines.append(item.text)
        elif isinstance(item, Table):
            lines += _rows(item)
    return lines


def _rows(table: Table) -> list[str]:
    rows = []
    for row in table.rows:
        cells, seen = [], set()
        for cell in row.cells:
            # A merged cell comes back once for each column it covers.
            if id(cell._tc) not in seen:
                seen.add(id(cell._tc))
                cells.append(_cell_text(cell))
        rows.append(CELL_GAP.join(c for c in cells if c))
    return rows


def _cell_text(cell) -> str:
    """One line for the whole cell, tables inside it included."""
    parts = _block(cell)
    return " ".join(" ".join(part.split()) for part in parts if part.strip())
