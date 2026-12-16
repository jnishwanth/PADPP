"""Spreadsheets: which columns hold personal data, and what the rules read from one."""

import csv
import io
import json
from contextlib import closing
from dataclasses import replace

import pytest

from padpp.api.uploads import accept
from padpp.doctypes.structured.handler import describe_columns
from padpp.models import DocType, Kind, Sensitivity, Table
from padpp.pipeline import Pipeline
from padpp.readers.tables import read_table
from synthetic.generate import make
from tests.helpers import assert_no_pii, table_as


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


# ---- through the whole service (fake finder: no models are loaded) ----


def run(services, data: bytes):
    return Pipeline(services).process(accept(services, data, "upload").document_id)


def csv_bytes(columns: dict[str, list[str]]) -> bytes:
    out = io.StringIO()
    csv.writer(out).writerows([list(columns), *zip(*columns.values(), strict=True)])
    return out.getvalue().encode()


def seen(result) -> dict:
    return result.to_json()["extracted_fields"]


def test_a_spreadsheet_is_structured_data_with_its_columns_and_rows(services):
    sample = table_as(make("table_customers", 1), "xlsx")
    result = run(services, sample.data)
    assert result.document_type == DocType.STRUCTURED_DATA
    fields = seen(result)
    assert fields["row_count"]["value"] == sample.truth.fields["row_count"]
    columns = fields["columns"]["value"]
    assert [c["name"] for c in columns] == list(sample.truth.fields["columns"])
    assert {c["name"]: c["kind"] for c in columns} == sample.truth.fields["columns"]
    assert all(set(c) == {"name", "value_type", "kind"} for c in columns)
    assert len(fields["rows"]["value"]) == sample.truth.fields["row_count"]
    assert all(len(row) == len(columns) for row in fields["rows"]["value"])
    assert [step["step"] for step in result.trace] == [
        "read",
        "classify",
        "rules",
        "check",
        "clean",
        "llm",
    ]
    assert result.trace[-1]["used"] is False


def test_personal_cells_are_tokens_or_masks_and_the_rest_of_each_row_is_kept(services):
    sample = table_as(make("table_customers", 1), "xlsx")
    fields = seen(run(services, sample.data))
    names = [c["name"] for c in fields["columns"]["value"]]
    rows = fields["rows"]["value"]
    for name, kind in sample.truth.fields["columns"].items():
        cells = [row[names.index(name)] for row in rows]
        if kind:
            # Whatever redaction.yaml says for the kind: a token, a mask or nothing, never the value.
            assert all(c is None or c.startswith(("<", "X")) for c in cells), name
            assert any(cells), name
    units = [row[names.index("Units")] for row in rows]
    assert all(type(u) is int for u in units)
    body = json.dumps(fields)
    # Names in the notes need the name detector, which a test without models does not have.
    assert_no_pii(
        body, replace(sample.truth, pii=[p for p in sample.truth.pii if p[0] != "PERSON"])
    )


def test_a_spreadsheet_with_a_personal_column_is_never_below_restricted_when_it_holds_aadhaar(
    services,
):
    sample = make("table_customers", 1)
    assert run(services, sample.data).sensitivity == Sensitivity.RESTRICTED


@pytest.mark.parametrize(
    ("columns", "level"),
    [
        ({"Item": ["a", "b"], "Units": ["1", "2"]}, Sensitivity.INTERNAL),
        # A heading says personal and the values are names no detector knows: still hidden.
        ({"Holder": ["Zed Quux", "Yan Poe"], "Units": ["1", "2"]}, Sensitivity.CONFIDENTIAL),
    ],
)
def test_the_level_follows_the_personal_columns(services, columns, level):
    assert run(services, csv_bytes(columns)).sensitivity == level


def test_personal_data_in_a_notes_column_is_hidden(services):
    notes = ["S/o Murugan Selvaraj, call 90000 00012", "Meter replaced in June"]
    result = run(services, csv_bytes({"S.No": ["1", "2"], "Notes": notes}))
    shown = json.dumps(result.to_json())
    assert "Murugan" not in shown and "90000" not in shown
    assert seen(result)["rows"]["value"][1] == [2, "Meter replaced in June"]
    # What was hidden can be got back by token, through the vault, by a person allowed to.
    assert "Murugan Selvaraj" in services.vault.load(result.document_id).values()


def test_a_heading_row_that_is_really_data_is_cleaned_too(services):
    result = run(services, csv_bytes({"90000 00012": ["x", "y"], "Units": ["1", "2"]}))
    assert "90000" not in json.dumps(result.to_json())


def test_a_number_with_leading_zeros_stays_text(services):
    rows = {"Order": ["007", "008"], "n": ["7", "8"]}
    assert seen(run(services, csv_bytes(rows)))["rows"]["value"][0] == ["007", 7]


def test_more_than_ten_thousand_rows_are_cut_with_a_warning(services):
    rows = {"n": [str(n) for n in range(10_005)], "m": ["x"] * 10_005}
    result = run(services, csv_bytes(rows))
    assert seen(result)["row_count"]["value"] == 10_000
    assert [(w.code, w.fields) for w in result.warnings] == [("rows_limited", ("rows",))]


def test_spreadsheets_never_use_an_llm(services):
    result = run(services, make("table_customers", 1).data)
    [llm] = [step for step in result.trace if step["step"] == "llm"]
    assert llm["used"] is False and "asked" not in llm  # the gateway was not even asked
    assert result.clean_text is not None  # nothing is sent, but the cleaned text is made
    with closing(services.db.connect()) as conn:
        assert conn.execute("SELECT COUNT(*) FROM llm_calls").fetchone() == (0,)


def test_a_spreadsheet_that_the_finder_cannot_search_still_hides_personal_columns(
    services, fake_finder
):
    fake_finder.ready = False  # a detector is missing
    result = run(services, make("table_customers", 1).data)
    assert [w.code for w in result.warnings] == ["pii_detection_unavailable"]
    assert result.clean_text is None
    assert "Aadhaar" in json.dumps(seen(result)["columns"])
    # A column that is personal as a whole needs no detector: its cells follow redaction.yaml.
    assert all(row[2].startswith("XXXX-XXXX-") for row in seen(result)["rows"]["value"])


def test_without_a_full_search_no_free_text_is_shown(services, fake_finder):
    fake_finder.ready = False  # a name detector is missing, so a name in a note would show
    notes = ["S/o Zed Quux, ward 4", "Meter replaced in June"]
    result = run(services, csv_bytes({"S.No": ["1", "2"], "Notes": notes, "Due": ["10.50", "0"]}))
    assert [w.code for w in result.warnings] == ["pii_detection_unavailable"]
    rows = seen(result)["rows"]["value"]
    assert rows == [[1, None, "10.50"], [2, None, "0"]]
    assert "Zed" not in json.dumps(result.to_json())


def test_a_workbook_with_a_second_sheet_gives_the_warning_other_sheets_ignored(services):
    import openpyxl

    book = openpyxl.Workbook()
    book.active.append(["Item", "Units"])
    book.active.append(["pump", 4])
    book.create_sheet("Second").append(["Item", "Units"])
    file = io.BytesIO()
    book.save(file)
    result = run(services, file.getvalue())
    assert [w.code for w in result.warnings] == ["other_sheets_ignored"]
    one = io.BytesIO()
    book.remove(book["Second"])
    book.save(one)
    assert run(services, one.getvalue()).warnings == []


def test_a_json_object_is_processed_as_a_table_of_one_row(services):
    body = b'{"export": "made-up", "records": [{"name": "Revathi Sundaram", "pan": "BQXDK4821M"}]}'
    result = run(services, body)
    assert result.document_type == DocType.STRUCTURED_DATA
    assert [w.code for w in result.warnings] == []
    assert len(seen(result)["rows"]["value"]) == 1
    assert "BQXDK4821M" not in json.dumps(result.to_json())


# ---- headings in other scripts and forms ----


def test_indic_and_full_width_headings_match_whole_words(tmp_path):
    (tmp_path / "xx.yaml").write_text(
        'column_headings:\n  AADHAAR: ["आधार संख्या", "Aadhaar"]\n  PERSON: ["பெயர்"]\n  PHONE: [Mobile]\n',
        encoding="utf-8",
    )
    sheet = table(
        {
            "आधार संख्या": ["1", "2"],
            "நோயாளி பெயர் (Name)": ["a", "b"],
            "ＡＡＤＨＡＡＲ": ["c", "d"],
            "MOBILE No": ["e", "f"],
            "आधारित": ["g", "h"],
        }
    )
    found = {c.name: c.kind for c in describe_columns(sheet, tmp_path)}
    assert found["आधार संख्या"] == Kind.AADHAAR
    assert found["நோயாளி பெயர் (Name)"] == Kind.PERSON
    assert found["ＡＡＤＨＡＡＲ"] == Kind.AADHAAR
    assert found["MOBILE No"] == Kind.PHONE
    assert found["आधारित"] is None  # a longer word is not the word


def test_the_added_heading_words_are_found():
    for heading in [
        "DOB",
        "Passport No",
        "Voter ID",
        "Driving Licence",
        "Customer",
        "Surname",
        "Pincode",
    ]:
        assert kinds_of(table({heading: ["1", "2"]}))[heading] is not None, heading


# ---- dates and amounts in typed columns are not hidden as unexplained numbers ----


def test_dates_and_amounts_in_typed_columns_are_shown_as_they_are(services):
    columns = {
        "Item": ["pump", "valve"],
        "Connected On": ["12-03-2026", "04-11-2025"],
        "Amount Due": ["2,450.00", "1234567.50"],
    }
    result = run(services, csv_bytes(columns))
    rows = seen(result)["rows"]["value"]
    assert rows == [["pump", "12-03-2026", "2,450.00"], ["valve", "04-11-2025", "1234567.50"]]
    assert "<NUMBER" not in json.dumps(result.to_json())


def test_the_sample_spreadsheets_dates_and_amounts_are_not_over_hidden(services):
    sample = table_as(make("table_customers", 1), "xlsx")
    fields = seen(run(services, sample.data))
    names = [c["name"] for c in fields["columns"]["value"]]
    for name in ("Connected On", "Amount Due"):
        cells = [row[names.index(name)] for row in fields["rows"]["value"]]
        assert cells and all(cell and "<NUMBER" not in str(cell) for cell in cells), name


def test_a_long_number_in_an_amount_column_is_still_hidden(services):
    """A column reads as an amount when every cell parses as one, and a card number does. Only
    what is the size of a date or an amount is let go."""
    columns = {
        "Item": ["a", "b", "c"],
        "Paid": ["2450.00", "4111111111111111", "98765432101.25"],
    }
    result = run(services, csv_bytes(columns))
    rows = seen(result)["rows"]["value"]
    assert rows[0][1] == "2450.00"
    assert "4111111111111111" not in json.dumps(result.to_json())
    assert "98765432101" not in json.dumps(result.to_json())


def test_an_id_in_a_date_or_amount_column_is_still_hidden(services):
    columns = {
        "Item": ["a", "b", "c"],
        "Paid": ["2450.00", "ABCDE1234F", "10.00"],  # not all amounts: a text column
        "Other": ["12-03-2026", "4821 7736 1094", "01-01-2026"],
    }
    shown = json.dumps(run(services, csv_bytes(columns)).to_json())
    assert "ABCDE1234F" not in shown and "4821 7736 1094" not in shown
