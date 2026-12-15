"""CSV, Excel and JSON become a Table of text. No LLM, and no guessing: a file that is not a
table is refused with a code.

Every number is read as exact digits. Excel keeps a long ID as a number (and shows it as
4.82177361094E+11), and a float would round it.
"""

import csv
import io
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal

import openpyxl

from padpp.models import Table
from padpp.readers.base import ReadError
from padpp.readers.limits import Limits

MAX_ROWS = 10_000
# The same order sniff uses: the first of these that splits the heading line wins.
_DELIMITERS = ",;\t|"


def read_table(
    data: bytes,
    file_type: str,
    max_rows: int = MAX_ROWS,
    max_unpacked_bytes: int = Limits().max_unpacked_bytes,
) -> Table:
    """`file_type` is what `sniff` said: csv, xlsx or json. Rows beyond `max_rows` are dropped
    and `truncated` says so. Errors are codes only: a library's message may quote a cell."""
    try:
        if file_type == "csv":
            lines = _csv_lines(data)
        elif file_type == "json":
            lines = _json_lines(data)
        elif file_type == "xlsx":
            lines = _xlsx_lines(data, max_unpacked_bytes)
        else:
            raise ReadError("unsupported_type")
        return _table(lines, max_rows)
    except ReadError:
        raise
    except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
        raise ReadError("damaged_file") from None


def _table(lines, max_rows: int) -> Table:
    """The first line with something in it is the headings, and each line after it a row."""
    columns: list[str] | None = None
    rows: list[list[str]] = []
    truncated = False
    for line in lines:
        cells = [_clean(cell) for cell in line]
        if not any(cells):
            continue
        if columns is None:
            columns = _names(cells)
        elif len(rows) == max_rows:
            truncated = True
            break
        else:
            # A row is as wide as the headings: a short one is padded, and cells past the last
            # heading are dropped, which loses them and so never shows them.
            rows.append((cells + [""] * len(columns))[: len(columns)])
    if columns is None or not rows:
        raise ReadError("empty_document")
    return Table(columns, rows, truncated)


def _clean(cell: object) -> str:
    return " ".join(_text(cell).split())  # no tab or line break: the cell must fit one place


def _names(cells: list[str]) -> list[str]:
    """Headings that are never blank and never repeat, so each column can be told by its name."""
    names: list[str] = []
    for number, name in enumerate(cells, 1):
        name = name or f"Column {number}"
        original, copy = name, 1
        while name in names:
            copy += 1
            name = f"{original} ({copy})"
        names.append(name)
    return names


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, datetime):
        day = value.strftime("%d-%m-%Y")
        return day if value.time() == datetime.min.time() else f"{day} {value:%H:%M:%S}"
    if isinstance(value, date):
        return value.strftime("%d-%m-%Y")
    if isinstance(value, float):
        # repr is the shortest text that gives the float back, which is what was written.
        value = Decimal(repr(value))
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value.is_finite() else str(value)
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _csv_lines(data: bytes):
    text = data.decode("utf-8-sig")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(_DELIMITERS, key=lambda d: len(next(csv.reader([first], delimiter=d), [])))
    return csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)


def _json_lines(data: bytes):
    # Decimal, so that 4.82177361094E+11 keeps its digits.
    rows = json.loads(data.decode("utf-8-sig"), parse_float=Decimal)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ReadError("unsupported_type")
    if not rows:
        raise ReadError("empty_document")
    columns = list(dict.fromkeys(key for row in rows for key in row))
    yield columns
    for row in rows:
        yield [row.get(column) for column in columns]


def _xlsx_lines(data: bytes, max_unpacked_bytes: int):
    # A zip can be tiny and unpack to gigabytes, so the unpacked size is checked first.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > max_unpacked_bytes:
            raise ReadError("damaged_file")
    # data_only: a formula gives the value Excel last worked out. Only the first sheet is read.
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        yield from book.worksheets[0].iter_rows(values_only=True)
    finally:
        book.close()
