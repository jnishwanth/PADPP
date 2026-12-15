"""Reading CSV, Excel and JSON into a Table, exactly and with limits."""

import io
import json

import openpyxl
import pytest

from padpp.models import Table
from padpp.readers.base import ReadError
from padpp.readers.document import Tools, load_tools, read_document
from padpp.readers.tables import MAX_ROWS, read_table
from synthetic.generate import make
from tests.conftest import CONFIG
from tests.helpers import table_as


def xlsx_of(*rows) -> bytes:
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(list(row))
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


@pytest.mark.parametrize("kind", ["csv", "xlsx", "json"])
def test_the_same_sheet_reads_the_same_in_every_format(kind):
    sample = make("table_customers", 1)
    table = read_table(table_as(sample, kind).data, kind)
    assert table.columns == list(sample.truth.fields["columns"])
    assert len(table.rows) == sample.truth.fields["row_count"]
    assert all(len(row) == len(table.columns) for row in table.rows)


def test_excel_numbers_keep_every_digit():
    table = read_table(xlsx_of(["id"], [482177361094], [4.82177361094e11]), "xlsx")
    assert [row[0] for row in table.rows] == ["482177361094", "482177361094"]


def test_json_numbers_keep_every_digit():
    data = json.dumps([{"id": 482177361094}, {"id": 4.82177361094e11}]).encode()
    assert [row[0] for row in read_table(data, "json").rows] == ["482177361094", "482177361094"]


def test_dates_are_day_first_text():
    from datetime import datetime

    table = read_table(xlsx_of(["on"], [datetime(2026, 3, 4)]), "xlsx")
    assert table.rows == [["04-03-2026"]]


def test_a_semicolon_csv_and_a_utf8_mark_are_read():
    table = read_table("﻿name;units\nA;1\nB;2\n".encode(), "csv")
    assert table.columns == ["name", "units"] and table.rows == [["A", "1"], ["B", "2"]]


def test_cells_have_no_tabs_or_line_breaks():
    table = read_table(b'a,b\n"one\ttwo\nthree",x\n', "csv")
    assert table.rows == [["one two three", "x"]]


def test_blank_and_repeated_headings_are_given_names():
    table = read_table(b"a,,a\n1,2,3\n", "csv")
    assert len(set(table.columns)) == 3 and table.columns[0] == "a"


def test_empty_rows_are_skipped_and_short_rows_padded():
    table = read_table(b"a,b,c\n1,2\n,,\n4,5,6\n", "csv")
    assert table.rows == [["1", "2", ""], ["4", "5", "6"]]


def test_rows_beyond_the_limit_are_dropped_and_flagged():
    lines = "a\n" + "\n".join(str(n) for n in range(MAX_ROWS + 5)) + "\n"
    table = read_table(lines.encode(), "csv")
    assert len(table.rows) == MAX_ROWS and table.truncated
    assert not read_table(b"a\n1\n", "csv").truncated


@pytest.mark.parametrize(
    ("data", "kind", "code"),
    [
        (b"a,b\n", "csv", "empty_document"),
        (b"[]", "json", "empty_document"),
        (b'{"a": 1}', "json", "unsupported_type"),
        (b"[1, 2]", "json", "unsupported_type"),
        (b"not a workbook", "xlsx", "damaged_file"),
    ],
)
def test_a_file_that_is_not_a_table_gives_only_a_code(data, kind, code):
    with pytest.raises(ReadError) as caught:
        read_table(data, kind)
    assert caught.value.code == code and str(caught.value) == code


def test_an_excel_file_that_unpacks_too_large_is_refused():
    with pytest.raises(ReadError) as caught:
        read_table(xlsx_of(["a"], [1]), "xlsx", max_unpacked_bytes=10)
    assert caught.value.code == "damaged_file"


@pytest.mark.parametrize("kind", ["csv", "xlsx", "json"])
def test_read_document_gives_a_table_and_no_pages(kind):
    tools: Tools = load_tools(CONFIG / "tools.yaml")
    sample = table_as(make("table_customers", 1), kind)
    doc = read_document(sample.data, tools)
    assert doc.pages == [] and isinstance(doc.table, Table)
    # The text the privacy steps search holds every cell.
    assert "Customer Name" in doc.text and sample.truth.pii[0][1] in doc.text


def test_the_table_text_has_a_cell_at_each_offset():
    doc = read_document(b"a,b\nxx,yy\nzz,ww\n", load_tools(CONFIG / "tools.yaml"))
    assert doc.table is not None
    for row, column, start, end in doc.table.cell_spans(doc.table_offset):
        cell = ([doc.table.columns, *doc.table.rows])[row][column]
        assert doc.text[start:end] == cell
