"""Spreadsheets: which columns hold personal data, and what the rules read from one."""

import pytest

from padpp.doctypes.structured.handler import describe_columns
from padpp.models import Kind, Table
from padpp.readers.tables import read_table
from synthetic.generate import make
from tests.helpers import table_as


def customers(kind: str) -> Table:
    return read_table(table_as(make("table_customers", 1), kind).data, kind)


def table(columns: dict[str, list[str]]) -> Table:
    heads = list(columns)
    return Table(heads, [list(row) for row in zip(*columns.values(), strict=True)])


def kinds_of(sheet: Table) -> dict[str, Kind | None]:
    return {c.name: c.kind for c in describe_columns(sheet)}


@pytest.mark.parametrize("ext", ["csv", "xlsx", "json"])
def test_columns_are_found(ext):
    found = {c.name: c.kind for c in describe_columns(customers(ext))}
    assert found["Customer Name"] == Kind.PERSON
    assert found["Aadhaar"] == Kind.AADHAAR
    assert found["Units"] is None


def test_every_personal_column_of_the_sample_is_found_and_no_other():
    truth = make("table_customers", 1).truth.fields["columns"]
    assert {
        name: str(kind) if kind else None for name, kind in kinds_of(customers("xlsx")).items()
    } == truth


def test_types_come_from_the_values():
    types = {c.name: c.value_type for c in describe_columns(customers("csv"))}
    assert types["S.No"] == types["Units"] == "int"
    assert types["Amount Due"] == "amount"
    assert types["Connected On"] == "date"
    assert types["Category"] == types["Notes"] == "text"


def test_badly_named_column_is_caught_by_its_values():
    assert describe_columns(table({"ref2": ["ABCDE1234F", "BXZDR5678K"]}))[0].kind == Kind.PAN


def test_half_of_the_values_is_enough_but_less_is_not():
    pans = ["ABCDE1234F", "BXZDR5678K"]
    assert kinds_of(table({"x": [*pans, "none", "n/a"]}))["x"] == Kind.PAN
    assert kinds_of(table({"x": [*pans, "none", "n/a", "-"]}))["x"] is None


def test_empty_cells_do_not_count_against_a_column():
    assert kinds_of(table({"x": ["ABCDE1234F", "", "", "", ""]}))["x"] == Kind.PAN


def test_an_id_inside_a_sentence_does_not_make_a_column_personal():
    assert kinds_of(table({"x": ["call 90000 00012 now", "ask ABCDE1234F"]}))["x"] is None


def test_excel_numbers_keep_every_digit_and_are_found_as_aadhaar():
    import io

    import openpyxl

    book = openpyxl.Workbook()
    for row in (["ref"], [482177361094], [4.82177361094e11]):
        book.active.append(row)
    file = io.BytesIO()
    book.save(file)
    sheet = read_table(file.getvalue(), "xlsx")
    assert [r[0] for r in sheet.rows] == ["482177361094", "482177361094"]
    assert describe_columns(sheet)[0].kind == Kind.AADHAAR


@pytest.mark.parametrize(
    ("heading", "kind"),
    [
        ("Mobile", Kind.PHONE),
        ("  E-mail ID ", Kind.EMAIL),
        ("PAN No.", Kind.PAN),
        ("Consumer Number", Kind.CONSUMER_NO),
        ("Owner name", Kind.PERSON),
        ("Postal address", Kind.ADDRESS),
        ("S.No", None),
        ("Company", None),
        ("Panel", None),
    ],
)
def test_headings_are_matched_as_whole_words(heading, kind):
    assert kinds_of(table({heading: ["1", "2"]}))[heading] == kind


def test_the_words_come_from_the_language_file():
    from padpp.languages import get_language

    words = get_language("en").column_headings
    assert {"aadhaar", "mobile"} <= {w for found in words.values() for w in found}
    assert set(words) <= {k.value for k in Kind}
