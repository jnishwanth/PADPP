from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from padpp.models import DocType, Issue, Sensitivity
from padpp.results import Result, Shown, json_value, nest, rehydrate


def shown(value, token=None, **more):
    return Shown(value, more.get("confidence", 0.95), "deterministic", False, token)


def test_nest_turns_numbered_names_into_lists():
    flat = {
        "board": shown("A"),
        "sellers.0.name": shown("<PERSON_1>"),
        "sellers.0.age": shown(40),
        "sellers.1.name": shown("<PERSON_2>"),
        "property.village": shown("<PLACE_1>"),
    }
    assert nest(flat) == {
        "board": flat["board"],
        "sellers": [
            {"name": flat["sellers.0.name"], "age": flat["sellers.0.age"]},
            {"name": flat["sellers.1.name"]},
        ],
        "property": {"village": flat["property.village"]},
    }


def test_nest_refuses_a_gap_in_a_list():
    with pytest.raises(ValueError):
        nest({"sellers.0.name": 1, "sellers.2.name": 2})


def test_nest_refuses_a_name_that_is_both_a_value_and_a_group():
    with pytest.raises(ValueError):
        nest({"a": 1, "a.b": 2})


def test_json_values():
    assert json_value(date(2026, 5, 17)) == "2026-05-17"
    assert json_value(Decimal("1905.6")) == "1905.60"
    assert json_value(Decimal(-12)) == "-12.00"
    assert json_value(245) == 245 and json_value("x") == "x" and json_value(None) is None
    assert json_value(True) is True
    with pytest.raises(TypeError):
        json_value(object())


def make_result():
    return Result(
        document_id="d1",
        document_type=DocType.EB_BILL,
        sensitivity=Sensitivity.CONFIDENTIAL,
        fields={
            "consumer_name": shown("<PERSON_1>", token="<PERSON_1>"),
            "consumer_pan": shown("XXXXX5678X", token="<PAN_1>"),
            "units_consumed": shown(245),
        },
        warnings=[Issue("units_mismatch", ("units_consumed",))],
        validation_errors=[],
        trace=[{"step": "read", "ms": 3}],
    )


def test_a_viewer_sees_no_private_token():
    body = make_result().to_json()
    assert body["sensitivity_level"] == "CONFIDENTIAL"  # the name, not the number 2
    assert body["document_type"] == "EB_BILL" and body["status"] == "completed"
    assert body["extracted_fields"]["consumer_name"] == {
        "value": "<PERSON_1>",
        "confidence": 0.95,
        "source": "deterministic",
        "needs_review": False,
    }
    assert body["warnings"] == [{"code": "units_mismatch", "fields": ["units_consumed"]}]
    assert body["processing_trace"] == [{"step": "read", "ms": 3}]
    assert "<PAN_1>" not in str(body)


def test_the_stored_form_keeps_the_token_and_reads_back_the_same():
    result = make_result()
    stored = result.to_json(private=True)
    assert stored["extracted_fields"]["consumer_pan"]["token"] == "<PAN_1>"
    assert "token" not in stored["extracted_fields"]["units_consumed"]
    assert Result.from_json(stored) == result


def test_rehydrate_puts_the_real_values_back_by_token():
    result = make_result()
    real = rehydrate(result, {"<PERSON_1>": "Murugan Selvaraj", "<PAN_1>": "ABCDE5678F"})
    assert real.fields["consumer_name"].value == "Murugan Selvaraj"
    assert real.fields["consumer_pan"].value == "ABCDE5678F"
    assert real.fields["units_consumed"].value == 245
    assert result.fields["consumer_name"].value == "<PERSON_1>"  # the original is not changed


def test_rehydrate_also_puts_real_values_back_inside_written_words():
    inside = Shown(
        "Plot <PLOT_NO_2> belonging to <PERSON_1>, near <PERSON_9>", 0.9, "deterministic", False
    )
    result = replace(make_result(), fields={"boundaries.north": inside})
    real = rehydrate(result, {"<PERSON_1>": "Murugan Selvaraj", "<PLOT_NO_2>": "31-H"})
    # <PERSON_9> is not in the vault any more, so it stays.
    assert real.fields["boundaries.north"].value == (
        "Plot 31-H belonging to Murugan Selvaraj, near <PERSON_9>"
    )


def test_a_token_the_vault_no_longer_has_stays_as_it_is():
    real = rehydrate(make_result(), {})
    assert real.fields["consumer_name"].value == "<PERSON_1>"


def test_rehydrated_json_has_no_private_token():
    real = rehydrate(make_result(), {"<PERSON_1>": "Murugan Selvaraj"})
    assert "token" not in real.to_json()["extracted_fields"]["consumer_name"]


def test_the_tokens_of_a_tables_cells_are_private_and_rehydrate_puts_the_originals_back():
    rows = Shown(
        [["<PERSON_1>", 1], [None, 2]],
        0.9,
        "deterministic",
        False,
        None,
        ((0, ("<PERSON_1>", None)),),
    )
    result = Result("d1", DocType.STRUCTURED_DATA, Sensitivity.RESTRICTED, {"rows": rows})
    assert "cells" not in result.to_json()["extracted_fields"]["rows"]
    stored = result.to_json(private=True)
    assert stored["extracted_fields"]["rows"]["cells"] == [
        {"column": 0, "tokens": ["<PERSON_1>", None]}
    ]
    again = Result.from_json(stored)
    assert again.fields["rows"].cells == rows.cells
    restored = rehydrate(again, {"<PERSON_1>": "Ravi Kumar"})
    assert restored.fields["rows"].value == [["Ravi Kumar", 1], [None, 2]]
    # A token the vault has lost is left as it is, and the result passed in is not changed.
    assert rehydrate(again, {}).fields["rows"].value == [["<PERSON_1>", 1], [None, 2]]
    assert again.fields["rows"].value == [["<PERSON_1>", 1], [None, 2]]
