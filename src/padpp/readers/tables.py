"""CSV, Excel and JSON become a Table of text. No LLM, and no guessing: a file that is not a
table is refused with a code. (A JSON list of objects is a row each; one object is one row.)

Every number is read as exact digits. Excel keeps a long ID as a number (and shows it as
4.82177361094E+11), and a float would round it.
"""

import csv
import io
import json
import zipfile
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal

import openpyxl

from padpp.models import Table
from padpp.readers.base import ReadError
from padpp.readers.limits import Limits

MAX_ROWS = 10_000
# What a real spreadsheet never reaches, and a small hostile file would: a header of thousands
# of columns padded over every row, a cell of a megabyte, or 20 MB of dense text.
MAX_COLUMNS = 200
MAX_CELL = 10_000  # characters in one cell
MAX_TEXT = 5_000_000  # characters in all the cells; rows beyond it are dropped and flagged
# A number whose exponent is larger is kept as it was written, not spelt out in digits.
_MAX_EXPONENT = 30
# The same order sniff uses: the first of these that splits the heading line wins.
_DELIMITERS = ",;\t|"


def read_table(
    data: bytes,
    file_type: str,
    max_rows: int = MAX_ROWS,
    max_unpacked_bytes: int = Limits().max_unpacked_bytes,
    max_columns: int = MAX_COLUMNS,
) -> Table:
    """`file_type` is what `sniff` said: csv, xlsx or json. Rows beyond `max_rows` or `MAX_TEXT`
    characters are dropped and `truncated` says so. More than `max_columns` columns, or a cell
    longer than `MAX_CELL`, is `too_large`. Errors are codes only: a library's message may
    quote a cell."""
    extra: dict[str, bool] = {}  # what a reader learns that is not in its lines
    try:
        if file_type == "csv":
            lines = _csv_lines(data)
        elif file_type == "json":
            lines = _json_lines(data)
        elif file_type == "xlsx":
            lines = _xlsx_lines(data, max_unpacked_bytes, max_columns, extra)
        else:
            raise ReadError("unsupported_type")
        table = _table(lines, max_rows, max_columns)
        return replace(table, other_sheets_ignored=extra.get("other_sheets", False))
    except ReadError:
        raise
    except Exception:  # noqa: BLE001 - a library may raise anything, and says too much
        raise ReadError("damaged_file") from None


def _table(lines, max_rows: int, max_columns: int) -> Table:
    """The first line with something in it is the headings, and each line after it a row."""
    columns: list[str] | None = None
    rows: list[list[str]] = []
    truncated, characters = False, 0
    for line in lines:
        if columns is not None:
            line = line[: len(columns)]  # cells past the last heading are dropped, never shown
        cells = [_clean(cell) for cell in line]
        if not any(cells):
            continue
        if columns is None:
            while not cells[-1]:
                cells.pop()  # a blank heading at the very end is not a column
            if len(cells) > max_columns:
                raise ReadError("too_large")
            columns = _names(cells)
            characters = sum(map(len, columns))
        else:
            characters += sum(map(len, cells))
            if len(rows) == max_rows or characters > MAX_TEXT:
                truncated = True
                break
            rows.append(cells + [""] * (len(columns) - len(cells)))
    if columns is None or not rows:
        raise ReadError("empty_document")
    return Table(columns, rows, truncated)


def _clean(cell: object) -> str:
    text = _text(cell)
    if len(text) > MAX_CELL:
        raise ReadError("too_large")
    return " ".join(text.split())  # no tab or line break: the cell must fit one place


def _names(cells: list[str]) -> list[str]:
    """Headings that are never blank and never repeat, so each column can be told by its name."""
    taken: set[str] = set()
    copies: dict[str, int] = {}
    names: list[str] = []
    for number, name in enumerate(cells, 1):
        name = name or f"Column {number}"
        original = name
        while name in taken:
            copies[original] = copies.get(original, 1) + 1
            name = f"{original} ({copies[original]})"
        taken.add(name)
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
        if not value.is_finite() or abs(value.adjusted()) > _MAX_EXPONENT:
            return str(value)  # 1E+999990 as written: expanding it would make a megabyte
        return format(value.normalize(), "f")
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
    if isinstance(rows, dict):
        rows = [rows]  # a single object is a table of one row
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ReadError("unsupported_type")
    if not rows:
        raise ReadError("empty_document")
    columns = list(dict.fromkeys(key for row in rows for key in row))
    yield columns
    for row in rows:
        yield [row.get(column) for column in columns]


def _xlsx_lines(data: bytes, max_unpacked_bytes: int, max_columns: int, extra: dict[str, bool]):
    # A zip can be tiny and unpack to gigabytes, so the unpacked size is checked first.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > max_unpacked_bytes:
            raise ReadError("damaged_file")
    # data_only: a formula gives the value Excel last worked out. Only the first sheet is read,
    # and `other_sheets_ignored` says when there were more.
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        extra["other_sheets"] = len(book.worksheets) > 1
        # One column more than allowed, so that a header that wide is seen and refused, while a cell
        # at XFD1 is never padded across 10,000 rows.
        yield from book.worksheets[0].iter_rows(max_col=max_columns + 1, values_only=True)
    finally:
        book.close()
