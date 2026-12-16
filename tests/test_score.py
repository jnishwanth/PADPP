"""The scoring behind evaluation/REPORT.md, checked on hand-made results before it scores any
real one: a score that is wrong would make every number in the report wrong."""

from decimal import Decimal

from evaluation.score import PrecisionRecall, field_scores, leak_rate, pii_scores
from synthetic.common import Truth


def truth(fields=None, pii=(), lookalikes=()):
    return Truth("EB_BILL", dict(fields or {}), list(pii), list(lookalikes))


def body(**fields):
    return {"extracted_fields": {name: {"value": value} for name, value in fields.items()}}


def test_leak_rate_counts_values_still_visible():
    assert (
        leak_rate(
            "Owner Murugan at <ADDRESS_1>",
            truth(pii=[("PERSON", "Murugan"), ("ADDRESS", "14 Main St")]),
        )
        == 0.5
    )


def test_leak_rate_is_zero_with_nothing_to_hide():
    assert leak_rate("anything at all", truth()) == 0.0


def test_a_field_is_right_only_with_the_same_value_and_type():
    scores = field_scores(
        body(total_amount="878.00", units_consumed="104", due_date=None),
        truth({"total_amount": Decimal("878.00"), "units_consumed": 104, "due_date": None}),
    )
    # 104 and "104" differ. A field rightly empty is not scored, or empty results would score.
    assert scores == {"total_amount": True, "units_consumed": False}


def test_a_value_the_truth_does_not_have_is_wrong():
    assert field_scores(body(arrears="1.00"), truth({"arrears": None})) == {"arrears": False}


def test_a_summary_is_not_scored_against_a_truth_that_has_none():
    """A notice's truth has `summary: null`: there is nothing to compare a summary with. Any
    summary, even a perfect one, used to count as wrong (10 of 10 notices)."""
    scores = field_scores(
        body(summary="A circular about holidays.", issuing_authority="X"),
        truth({"summary": None, "issuing_authority": "X"}),
    )
    assert scores == {"issuing_authority": True}


def test_a_summary_is_still_scored_when_the_truth_has_one():
    assert field_scores(body(summary="A"), truth({"summary": "B"})) == {"summary": False}
    assert field_scores(body(summary="A"), truth({"summary": "A"})) == {"summary": True}


def test_a_missing_value_is_wrong():
    assert field_scores(body(), truth({"arrears": Decimal(5)})) == {"arrears": False}


def test_precision_and_recall_by_kind():
    scores = pii_scores(
        [("PERSON", "murugan k"), ("PERSON", "Chennai"), ("PAN", "ABCDE1234F")],
        truth(pii=[("PERSON", "Murugan K"), ("PERSON", "Lakshmi R"), ("PAN", "ABCDE1234F")]),
    )
    assert scores["PERSON"] == PrecisionRecall(found=2, right=1, true=2, caught=1)
    assert scores["PERSON"].precision == 0.5 and scores["PERSON"].recall == 0.5
    assert scores["PAN"].precision == 1.0 and scores["PAN"].recall == 1.0


def test_hiding_a_lookalike_lowers_precision():
    scores = pii_scores([("CODE", "29WWCDT0558Z1ZP")], truth(lookalikes=["29WWCDT0558Z1ZP"]))
    assert scores["CODE"] == PrecisionRecall(found=1, right=0, true=0, caught=0)
    assert scores["CODE"].recall is None  # nothing of that kind to find


def test_a_part_of_a_value_counts_when_it_is_long_enough():
    # An address hidden in two pieces is still caught; three letters prove nothing.
    scores = pii_scores(
        [("ADDRESS", "14 Main Street"), ("PERSON", "Ram")],
        truth(pii=[("ADDRESS", "14 Main Street, Erode - 638052"), ("PERSON", "Ramesh Kumar")]),
    )
    assert scores["ADDRESS"].recall == 1.0
    assert scores["PERSON"].recall == 0.0


def test_a_spreadsheet_is_scored_by_its_columns_and_their_kinds():
    got = {
        "extracted_fields": {
            "row_count": {"value": 2},
            "columns": {
                "value": [{"name": "Name", "kind": "PERSON"}, {"name": "Units", "kind": None}]
            },
            # Personal cells are blank by design and the truth has no rows: not scored.
            "rows": {"value": [["", "4"], ["", "5"]]},
        }
    }
    want = truth({"row_count": 2, "columns": {"Name": "PERSON", "Units": None}})
    assert field_scores(got, want) == {"columns": True, "row_count": True}
    want = truth({"row_count": 2, "columns": {"Name": None, "Units": None}})
    assert field_scores(got, want)["columns"] is False


def test_amounts_in_a_truth_file_are_read_as_decimals_so_they_compare_like_the_generators(tmp_path):
    """The held-out bill's truth stores 135.0, and the service writes "135.00": read as a float,
    the truth never equalled it and four amounts that were right counted as wrong."""
    from evaluation.run import HELDOUT, _truth_from
    from tests.helpers import as_json

    path = tmp_path / "bill.truth.json"
    path.write_text(
        '{"doc_type": "EB_BILL", "fields": {"fixed_charges": 135.0, "taxes": 338.16, '
        '"units_consumed": 285, "consumer_name": "A B"}, "pii": []}',
        "utf-8",
    )
    fields = _truth_from(path).fields
    assert fields["fixed_charges"] == Decimal("135.0") and isinstance(fields["taxes"], Decimal)
    assert isinstance(fields["units_consumed"], int)  # a count stays a whole number
    shown = {name: as_json(name, value) for name, value in fields.items()}
    assert shown["fixed_charges"] == "135.00" and shown["taxes"] == "338.16"

    held = _truth_from(HELDOUT / "bill.truth.json").fields
    assert as_json("energy_charges", held["energy_charges"]) == "1978.50"


def test_an_address_is_right_when_its_words_are_right_whatever_the_commas():
    """Bills print an address either as one comma-separated line that wraps, or one part per
    line. Both are the same address."""
    want = truth(
        {"service_address": "Flat 12, Shreeram Apartments, Karve Road, Kothrud, Pune - 411038"}
    )
    got = body(service_address="Flat 12, Shreeram Apartments Karve Road, Kothrud Pune - 411038")
    assert field_scores(got, want) == {"service_address": True}
    other = body(service_address="Flat 21, Shreeram Apartments Karve Road, Kothrud Pune - 411038")
    assert field_scores(other, want) == {"service_address": False}


def test_a_field_the_truth_does_not_list_at_all_is_not_scored():
    """A truth file made by someone else may list only the brief's fields; an extra one the
    service read (an arrears line) is then neither right nor wrong. Listed as None, it is wrong."""
    want = truth({"total_amount": Decimal("10.00")})
    got = body(total_amount="10.00", arrears="0.00")
    assert field_scores(got, want) == {"total_amount": True}


def test_an_extra_party_is_still_wrong_even_when_the_truth_does_not_list_it():
    want = truth({"sellers.0.name": "Murugan"})
    got = body(**{"sellers.0.name": "Murugan", "sellers.1.name": "Ghost"})
    assert field_scores(got, want) == {"sellers.0.name": True, "sellers.1.name": False}
