"""What the finder found inside a spreadsheet's text, traced back to cells."""

import pytest

from padpp.models import Field, Finding, Kind, Sensitivity, Source, Table
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.searched import search
from padpp.privacy.tables import hide_found_columns, hide_in_table
from padpp.privacy.tokens import TokenBook
from padpp.results import Shown
from tests.conftest import CONFIG


def finding(kind: Kind, start: int, end: int) -> Finding:
    return Finding(kind, start, end, Source.deterministic, 0.9)


def fields_of(table: Table) -> dict[str, Field]:
    columns = [{"name": n, "value_type": "text", "kind": None} for n in table.columns]
    return {
        "columns": Field(columns, 0.95, Source.deterministic),
        "rows": Field([list(r) for r in table.rows], 0.95, Source.deterministic),
    }


def whole_cells(table: Table, column: int, kind: Kind, only: int | None = None) -> list[Finding]:
    """A finding over the whole of each cell of a column (or of the first `only`)."""
    spans = [s for s in table.cell_spans() if s[1] == column and s[0] > 0]
    return [finding(kind, a, b) for _, _, a, b in spans[:only]]


TABLE = Table(
    ["who", "note", "n"], [["Ravi Kumar", "call him", "1"], ["Asha Rao", "ok", "2"], ["", "x", "3"]]
)


def test_a_column_the_finder_found_names_in_is_hidden_whatever_its_heading():
    found = whole_cells(TABLE, 0, Kind.PERSON)
    out = hide_found_columns(fields_of(TABLE), TABLE, 0, found)
    assert out["columns"].value[0]["kind"] == "PERSON"
    assert [row[0] for row in out["rows"].value] == [None, None, None]
    assert [row[1] for row in out["rows"].value] == ["call him", "ok", "x"]  # the others stay


def test_half_of_the_filled_cells_is_enough_but_less_is_not():
    two = Table(["a"], [["Ravi Kumar"], ["Asha Rao"], ["Zed"], ["Yan"]])
    assert (
        hide_found_columns(fields_of(two), two, 0, whole_cells(two, 0, Kind.PERSON, 2))[
            "columns"
        ].value[0]["kind"]
        == "PERSON"
    )
    assert (
        hide_found_columns(fields_of(two), two, 0, whole_cells(two, 0, Kind.PERSON, 1))[
            "columns"
        ].value[0]["kind"]
        is None
    )


def test_a_cell_with_only_part_of_it_found_does_not_count():
    table = Table(["a"], [["call Ravi Kumar"], ["call Asha Rao"]])
    spans = [s for s in table.cell_spans() if s[0] > 0]
    found = [finding(Kind.PERSON, a + 5, b) for _, _, a, b in spans]
    assert hide_found_columns(fields_of(table), table, 0, found)["columns"].value[0]["kind"] is None


@pytest.mark.parametrize("kind", [Kind.AMOUNT, Kind.NUMBER, Kind.CODE, Kind.PINCODE])
def test_kinds_that_are_not_personal_do_not_hide_a_column(kind):
    out = hide_found_columns(fields_of(TABLE), TABLE, 0, whole_cells(TABLE, 2, kind))
    assert out["columns"].value[2]["kind"] is None


def test_a_column_the_rules_already_hid_is_left_alone():
    fields = fields_of(TABLE)
    fields["columns"].value[0]["kind"] = "PAN"
    assert hide_found_columns(fields, TABLE, 0, whole_cells(TABLE, 0, Kind.PERSON)) == fields


def test_fields_the_rules_did_not_fill_are_left_alone():
    empty = {
        "columns": Field(None, 0.0, Source.deterministic),
        "rows": Field(None, 0.0, Source.deterministic),
    }
    assert hide_found_columns(empty, TABLE, 0, []) == empty


def test_the_table_is_found_where_the_offset_says():
    table = Table(["a"], [["Ravi Kumar"]])
    found = [finding(Kind.PERSON, 7 + 2, 7 + 12)]  # "a\n" is 2 characters
    assert (
        hide_found_columns(fields_of(table), table, 7, found)["columns"].value[0]["kind"]
        == "PERSON"
    )


# ---- the cells themselves ----


class Finder:
    ready = True

    def __init__(self, found):
        self.found = found

    def find(self, text, language, known, allowed):
        return self.found(text)


def hidden(table: Table, found, level=Sensitivity.CONFIDENTIAL, offset=0, prefix=""):
    fields = fields_of(table)
    text = prefix + table.text()
    searched = search(Finder(lambda _: found), text)
    shown = {name: Shown(f.value, 0.9, "deterministic", False) for name, f in fields.items()}
    rules = RedactionRules.load(CONFIG / "redaction.yaml")
    book = TokenBook("d1")
    out = hide_in_table(table, text, offset, shown, searched, book, rules, level)
    return out, book


def test_a_finding_in_a_cell_is_replaced_by_its_token_in_that_cell_only():
    table = Table(["a", "b"], [["call Ravi Kumar now", "fine"], ["x", "Ravi Kumar"]])
    spans = {(r, c): (a, b) for r, c, a, b in table.cell_spans()}
    a1, _ = spans[(1, 0)]
    a2, b2 = spans[(2, 1)]
    out, book = hidden(table, [finding(Kind.PERSON, a1 + 5, a1 + 15), finding(Kind.PERSON, a2, b2)])
    assert out["rows"].value == [["call <PERSON_1> now", "fine"], ["x", "<PERSON_1>"]]
    assert book.originals()["<PERSON_1>"][1] == "Ravi Kumar"


def test_a_finding_that_crosses_two_cells_hides_the_part_in_each():
    table = Table(["a", "b"], [["Ravi", "Kumar"]])
    spans = {(r, c): (a, b) for r, c, a, b in table.cell_spans()}
    out, _ = hidden(table, [finding(Kind.PERSON, spans[(1, 0)][0], spans[(1, 1)][1])])
    assert out["rows"].value == [["<PERSON_1>", "<PERSON_1>"]]


def test_headings_are_cleaned_too_and_a_hidden_cell_stays_hidden():
    table = Table(["Ravi", "b"], [["x", "y"]])
    fields = fields_of(table)
    fields["rows"].value[0][1] = None
    text = table.text()
    searched = search(Finder(lambda _: [finding(Kind.PERSON, 0, 4)]), text)
    shown = {n: Shown(f.value, 0.9, "deterministic", False) for n, f in fields.items()}
    rules = RedactionRules.load(CONFIG / "redaction.yaml")
    out = hide_in_table(
        table, text, 0, shown, searched, TokenBook("d1"), rules, Sensitivity.INTERNAL
    )
    assert out["columns"].value[0]["name"] == "<PERSON_1>"
    assert out["rows"].value == [["x", None]]


def test_numbers_that_nothing_found_stay_numbers():
    table = Table(["a"], [["7"]])
    fields = fields_of(table)
    fields["rows"].value[0][0] = 7
    text = table.text()
    searched = search(Finder(lambda _: []), text)
    shown = {n: Shown(f.value, 0.9, "deterministic", False) for n, f in fields.items()}
    rules = RedactionRules.load(CONFIG / "redaction.yaml")
    out = hide_in_table(
        table, text, 0, shown, searched, TokenBook("d1"), rules, Sensitivity.INTERNAL
    )
    assert out["rows"].value == [[7]]


def test_a_table_and_a_result_of_different_shape_are_refused():
    table = Table(["a"], [["x"], ["y"]])
    shown = {
        "columns": Shown([{"name": "a"}], 0.9, "deterministic", False),
        "rows": Shown([["x"]], 0.9, "deterministic", False),
    }
    searched = search(Finder(lambda _: []), table.text())
    rules = RedactionRules.load(CONFIG / "redaction.yaml")
    with pytest.raises(ValueError, match="shape"):
        hide_in_table(
            table, table.text(), 0, shown, searched, TokenBook("d1"), rules, Sensitivity.INTERNAL
        )


def test_a_name_found_without_its_initial_still_counts():
    table = Table(["a"], [["S. Manimaran"], ["R. Kumar"]])
    spans = [span for span in table.cell_spans() if span[0] > 0]
    found = [finding(Kind.PERSON, start + 3, end) for _, _, start, end in spans]
    kind = hide_found_columns(fields_of(table), table, 0, found)["columns"].value[0]["kind"]
    assert kind == "PERSON"


def test_cells_of_a_text_column_are_blank_when_the_search_was_not_complete():
    table = Table(["n", "note", "due"], [["1", "Zed Quux", "10.50"]])
    fields = fields_of(table)
    fields["columns"].value[0]["value_type"] = "int"
    fields["columns"].value[2]["value_type"] = "amount"
    text = table.text()
    finder = Finder(lambda _: [])
    finder.ready = False
    searched = search(finder, text)
    shown = {n: Shown(f.value, 0.9, "deterministic", False) for n, f in fields.items()}
    rules = RedactionRules.load(CONFIG / "redaction.yaml")
    out = hide_in_table(
        table, text, 0, shown, searched, TokenBook("d1"), rules, Sensitivity.INTERNAL
    )
    assert out["rows"].value == [["1", None, "10.50"]]


# ---- A model's ID that runs over the edge of a cell ----
# Chitragupta read "1027<tab>2450.00" (Units, Amount Due) as one Aadhaar, so both cells showed an
# Aadhaar's mask. A piece of such a finding is hidden only if it has that ID's shape on its own.


def model_finding(kind: Kind, start: int, end: int) -> Finding:
    return Finding(kind, start, end, Source.local_model, 0.9)


def across(table: Table, first: tuple[int, int], last: tuple[int, int]) -> tuple[int, int]:
    spans = {(r, c): (a, b) for r, c, a, b in table.cell_spans()}
    return spans[first][0], spans[last][1]


@pytest.mark.parametrize("kind", [Kind.AADHAAR, Kind.PHONE])
def test_a_models_id_across_two_number_cells_leaves_both_numbers(kind):
    table = Table(["Units", "Amount Due"], [["1027", "2450.00"]])
    out, _ = hidden(table, [model_finding(kind, *across(table, (1, 0), (1, 1)))])
    assert out["rows"].value == [["1027", "2450.00"]]


def test_a_real_id_in_its_cell_stays_hidden_when_the_models_finding_spills_over():
    table = Table(["Aadhaar", "Units"], [["4821 7736 1094", "12"]])
    out, _ = hidden(table, [model_finding(Kind.AADHAAR, *across(table, (1, 0), (1, 1)))])
    [[aadhaar, units]] = out["rows"].value
    assert "4821" not in aadhaar and "7736" not in aadhaar and units == "12"


def test_a_models_name_across_two_cells_still_hides_both_parts():
    table = Table(["a", "b"], [["Ravi", "Kumar"]])
    out, _ = hidden(table, [model_finding(Kind.PERSON, *across(table, (1, 0), (1, 1)))])
    assert out["rows"].value == [["<PERSON_1>", "<PERSON_1>"]]


# ---- a personal column ----


def personal_columns(table: Table, **kinds: Kind):
    """`hidden`, with the named columns marked personal and their cells emptied, as the rules
    and `hide_found_columns` leave them."""
    fields = fields_of(table)
    listed = [
        dict(c, kind=str(kinds[c["name"]]) if c["name"] in kinds else None)
        for c in fields["columns"].value
    ]
    rows = [
        [None if c["kind"] else cell for cell, c in zip(r, listed, strict=True)]
        for r in fields["rows"].value
    ]
    text = table.text()
    shown = {
        "columns": Shown(listed, 0.9, "deterministic", False),
        "rows": Shown(rows, 0.9, "deterministic", False),
    }
    rules = RedactionRules.load(CONFIG / "redaction.yaml")
    book = TokenBook("d1")
    return shown, text, book, rules


def test_a_personal_columns_cells_follow_the_rules_for_their_kind_and_reach_the_book():
    table = Table(["who", "id", "n"], [["Ravi Kumar", "4821 7736 1094", "1"], ["", "", "2"]])
    shown, text, book, rules = personal_columns(table, who=Kind.PERSON, id=Kind.AADHAAR)
    out = hide_in_table(
        table,
        text,
        0,
        shown,
        search(Finder(lambda _: []), text),
        book,
        rules,
        Sensitivity.CONFIDENTIAL,
    )
    assert out["rows"].value == [["<PERSON_1>", "XXXX-XXXX-1094", "1"], [None, None, "2"]]
    assert out["rows"].cells == ((0, ("<PERSON_1>", None)), (1, ("<AADHAAR_1>", None)))
    assert book.originals()["<AADHAAR_1>"] == (Kind.AADHAAR, "4821 7736 1094")


def test_a_personal_column_is_not_blanked_when_a_detector_is_missing():
    table = Table(["who", "note"], [["Ravi Kumar", "call Zed"]])
    shown, text, book, rules = personal_columns(table, who=Kind.PERSON)
    finder = Finder(lambda _: [])
    finder.ready = False  # the search is then not complete
    searched = search(finder, text)
    out = hide_in_table(table, text, 0, shown, searched, book, rules, Sensitivity.CONFIDENTIAL)
    assert out["rows"].value == [["<PERSON_1>", None]]
