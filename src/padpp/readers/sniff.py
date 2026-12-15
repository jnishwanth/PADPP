"""What a file is, from its bytes alone.

A file name may hold a person's name, and uploads arrive with none the service can trust, so
the type is decided by looking inside.
"""

import csv
import io
import json
import zipfile

# A PDF may start with a few stray bytes. The format allows up to 1024 before the header.
_PDF_WINDOW = 1024
_DELIMITERS = ",;\t|"
_ROWS_CHECKED = 20
# A one-column file has no delimiter to go by, so its lines must at least be short, like cells.
_ONE_COLUMN_LINE = 200


def sniff(data: bytes) -> str | None:
    """pdf, docx, xlsx, csv, json, png or jpg. None when it is none of these.

    "zip" means the file begins like a Word or Excel file but cannot be opened as a zip.
    """
    if data.find(b"%PDF-", 0, _PDF_WINDOW) >= 0:
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        return _zip_kind(data)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    # Any control character but a tab or a line break means this is not text.
    if any(ord(c) < 32 and c not in "\t\r\n" for c in text):
        return None
    if _is_json(text):
        return "json"
    if _is_csv(text):
        return "csv"
    return None


def _zip_kind(data: bytes) -> str | None:
    try:
        names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
    except zipfile.BadZipFile:
        return "zip"
    if "word/document.xml" in names:
        return "docx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    return None


def _is_json(text: str) -> bool:
    if not text.lstrip().startswith(("{", "[")):
        return False
    try:
        return isinstance(json.loads(text), dict | list)
    except ValueError:
        return False


def _is_csv(text: str) -> bool:
    """At least two lines, with the same number of fields, and more than one, in every line
    of the first few. A sentence with commas in it fails the first test. A file with no
    delimiter anywhere is one column if every line is short."""
    lines = [line for line in text.splitlines()[:_ROWS_CHECKED] if line.strip()]
    if len(lines) < 2:
        return False
    for delimiter in _DELIMITERS:
        try:
            counts = {len(next(csv.reader([line], delimiter=delimiter))) for line in lines}
        except csv.Error:
            continue
        if len(counts) == 1 and counts.pop() > 1:
            return True
    return all(
        len(line) <= _ONE_COLUMN_LINE and not any(d in line for d in _DELIMITERS) for line in lines
    )
