"""Filling gaps: only the required fields that are missing or doubtful are asked for, an answer
is trusted at most 0.7 and says where it came from, it replaces a rule's value only if the sums
then work, and the service still answers when the LLM is down."""

import re
from contextlib import closing
from decimal import Decimal

import pytest

from padpp.confidence import after_checks
from padpp.doctypes import handlers_for
from padpp.filling import merge_answers, resolve_tokens
from padpp.models import DocType, Field, Kind, Source
from synthetic.generate import make
from tests.conftest import CONFIG
from tests.helpers import assert_no_pii, digital, redraw

BILL = handlers_for(CONFIG)[DocType.EB_BILL]
DET = Source.deterministic


def empty_bill(**values) -> dict[str, Field]:
    fields = {spec.name: Field(None, 0.0, DET, spec.kind) for spec in BILL.fields}
    return fields | {name: Field(value, 0.95, DET) for name, value in values.items()}


def fix_units(rule: int, llm: str) -> Field:
    """Readings of 1000 and 1245, units read by the rules as `rule`, and the LLM's answer."""
    fields = empty_bill(previous_reading=1000, current_reading=1245, units_consumed=rule)
    merged = merge_answers(fields, {"units_consumed": llm}, BILL, Source.llm)
    return after_checks(merged, BILL.check(merged))["units_consumed"]


def test_llm_wins_only_if_the_sums_then_work():
    assert fix_units(rule=254, llm="245").value == 245
    kept = fix_units(rule=254, llm="250")
    assert kept.value == 254 and kept.needs_review and kept.source == DET


def test_a_missing_value_is_kept_only_if_the_sums_then_work():
    fields = empty_bill(fixed_charges=Decimal(100), energy_charges=Decimal(800))
    fields |= {"taxes": Field(Decimal(50), 0.95, DET)}
    right = merge_answers(fields, {"total_amount": "950.00"}, BILL, Source.llm)
    wrong = merge_answers(fields, {"total_amount": "1,500.00"}, BILL, Source.llm)
    assert right["total_amount"].value == Decimal("950.00")
    assert wrong["total_amount"].value is None


def test_an_answer_that_is_not_a_value_of_its_type_is_dropped():
    fields = empty_bill()
    merged = merge_answers(
        fields, {"bill_date": "soon", "units_consumed": "many"}, BILL, Source.llm
    )
    assert merged["bill_date"].value is None and merged["units_consumed"].value is None


def test_an_answer_agreeing_with_the_rules_leaves_the_rules_value():
    fields = empty_bill(units_consumed=245)
    merged = merge_answers(fields, {"units_consumed": "245"}, BILL, Source.llm)
    assert merged["units_consumed"].source == DET


@pytest.mark.parametrize("source", [Source.llm, Source.local_model])
def test_an_answer_is_capped_labelled_and_marked_for_review(source):
    merged = merge_answers(empty_bill(), {"tariff_category": "LT-1"}, BILL, source)
    field = merged["tariff_category"]
    assert (field.value, field.source, field.confidence, field.needs_review) == (
        "LT-1",
        source,
        0.7,
        True,
    )


# ---- Through the whole pipeline ----


def bill_with_a_pan():
    return redraw("bill_bescom", 1, add="PAN of the account holder: ABCDE1234F")


@pytest.fixture(params=["external", "local"])
def filled_field(request, system):
    """The tariff, which the rules forget and the LLM answers. A bill with a PAN is RESTRICTED,
    so only the local model may see it."""
    bill = make("bill_bescom", 1) if request.param == "external" else bill_with_a_pan()
    system.forget_rule_results("tariff_category")
    system.spy.answer = {"tariff_category": "LT-1"}
    result = system.process(bill.data)
    assert system.spy.zones == [request.param]
    return result.fields["tariff_category"]


def test_llm_answers_are_capped_and_labelled(filled_field):
    assert filled_field.value == "LT-1"
    assert filled_field.confidence <= 0.7 and filled_field.source in {"llm", "local_model"}
    assert filled_field.needs_review


def test_an_external_answer_is_llm_and_a_local_one_local_model(system):
    system.forget_rule_results("tariff_category")
    system.spy.answer = {"tariff_category": "LT-1"}
    outside = system.process(make("bill_bescom", 1).data).fields["tariff_category"]
    inside = system.process(bill_with_a_pan().data).fields["tariff_category"]
    assert (outside.source, inside.source) == ("llm", "local_model")


def llm_step(result) -> dict:
    [step] = [step for step in result.trace if step["step"] == "llm"]
    return step


def test_only_the_gaps_are_asked(system):
    # Neither field is in a check, so forgetting them puts no other field in doubt.
    system.forget_rule_results("tariff_category", "due_date")
    system.process(make("bill_bescom", 1).data)
    [schema] = system.spy.schemas
    assert set(schema["properties"]) == {"tariff_category", "due_date"}


def test_a_charge_forgotten_puts_the_sum_in_doubt_and_its_parts_are_asked_too(system):
    system.forget_rule_results("taxes")
    system.process(make("bill_bescom", 1).data)
    [schema] = system.spy.schemas
    assert {"taxes", "total_amount", "fixed_charges", "energy_charges"} <= set(schema["properties"])


def test_a_right_answer_puts_the_sum_right_and_the_doubt_goes(system):
    taxes = digital("bill_bescom", 1).truth.fields["taxes"]
    system.forget_rule_results("taxes")
    system.spy.answer = {"taxes": f"{taxes:.2f}"}
    result = system.process(make("bill_bescom", 1).data)
    assert result.fields["taxes"].value == f"{taxes:.2f}" and result.fields["taxes"].source == "llm"
    assert "total_mismatch" not in [w.code for w in result.warnings]
    assert result.fields["total_amount"].source == "deterministic"
    assert result.fields["total_amount"].confidence > 0.9


def test_a_value_that_fails_a_check_is_asked_again_and_the_checks_run_again(system):
    units = digital("bill_bescom", 1).truth.fields["units_consumed"]
    bill = redraw("bill_bescom", 1, {str(units): str(units + 9)})
    # The LLM reads the bill as printed, so it also says units + 9: the sums still fail.
    system.spy.answer = {"units_consumed": str(units + 9)}
    result = system.process(bill.data)
    [schema] = system.spy.schemas
    assert {"units_consumed", "previous_reading", "current_reading"} <= set(schema["properties"])
    assert "units_mismatch" in [w.code for w in result.warnings]
    assert result.fields["units_consumed"].needs_review


def test_the_trace_says_what_was_asked_of_whom_under_which_policy(system):
    system.forget_rule_results("tariff_category")
    step = llm_step(system.process(make("bill_bescom", 1).data))
    assert step["used"] is True
    assert (step["model"], step["policy"], step["outcome"]) == (
        "external-spy",
        "confidential_cleaned_text",
        "not_found",
    )
    assert step["asked"] == ["tariff_category"] and step["filled"] == []


def test_llm_down_still_gives_rule_results(system):
    system.forget_rule_results("tariff_category", "taxes")
    system.spy.fail = True
    result = system.process(make("bill_bescom", 1).data)
    body = result.to_json()
    assert body["status"] == "completed"
    assert "llm_unavailable" in [w.code for w in result.warnings]
    assert llm_step(result)["outcome"] == "unavailable"
    assert result.fields["total_amount"].value is not None  # the rules' results are all there


def test_each_call_is_in_the_call_log(system):
    system.forget_rule_results("tariff_category")
    result = system.process(make("bill_bescom", 1).data)
    with closing(system.services.db.connect()) as conn:
        rows = conn.execute("SELECT document_id, model, policy, outcome FROM llm_calls").fetchall()
    assert rows == [(result.document_id, "external-spy", "confidential_cleaned_text", "not_found")]


# ---- Answers that name a token ----


def test_a_token_answer_becomes_the_value_behind_it(system):
    bill = make("bill_bescom", 1)
    system.forget_rule_results("consumer_name")
    system.name_model_finds(bill.truth.fields["consumer_name"])
    system.spy.answer = lambda prompt: {"consumer_name": re.search(r"<PERSON_\d+>", prompt)[0]}
    result = system.process(bill.data)
    field = result.fields["consumer_name"]
    assert re.fullmatch(r"<PERSON_\d+>", field.value) and field.source == "llm"
    assert (
        system.services.vault.load(result.document_id)[field.token]
        == (bill.truth.fields["consumer_name"])
    )
    for prompt in system.spy.prompts:
        assert_no_pii(prompt, bill.truth)


def test_a_token_answer_for_a_field_without_a_kind_is_refused(system):
    # The tariff would be shown as it is, so the hidden name behind the token would be shown too.
    bill = make("bill_bescom", 1)
    system.forget_rule_results("tariff_category")
    system.spy.answer = lambda prompt: {"tariff_category": re.search(r"<PERSON_\d+>", prompt)[0]}
    result = system.process(bill.data)
    assert result.fields["tariff_category"].value is None
    assert_no_pii(str(result.to_json()), bill.truth)


def test_a_token_of_another_kind_is_refused(system):
    system.forget_rule_results("consumer_name")
    system.spy.answer = lambda prompt: {"consumer_name": re.search(r"<ADDRESS_\d+>", prompt)[0]}
    result = system.process(make("bill_bescom", 1).data)
    assert result.fields["consumer_name"].value is None


SPECS = {spec.name: spec for spec in BILL.fields}
ORIGINALS = {
    "<PERSON_1>": (Kind.PERSON, "Murugan Selvaraj"),
    "<ADDRESS_1>": (Kind.ADDRESS, "12, Anna Salai"),
}


@pytest.mark.parametrize(
    "name,answer,kept",
    [
        ("consumer_name", "<PERSON_1>", "Murugan Selvaraj"),
        ("consumer_name", " <PERSON_1> ", "Murugan Selvaraj"),
        ("consumer_name", "<ADDRESS_1>", None),  # a token of another kind
        ("consumer_name", "<PERSON_9>", None),  # a token the cleaning never made
        ("consumer_name", "Sri <PERSON_1>", None),  # a token and more
        # A personal value is always hidden in what the LLM sees, so a plain answer is a mask,
        # a part of a value or a guess, never the value.
        ("consumer_number", "XXXXXX1234", None),
        ("tariff_category", "LT-1", "LT-1"),
        # The tariff is shown as it is, so the value behind a token would be shown too.
        ("tariff_category", "<PERSON_1>", None),
        ("tariff_category", "LT-1 <PERSON_1>", None),
        ("tariff_category", "\uff1cPERSON_1\uff1e", None),  # full-width brackets
    ],
)
def test_tokens_in_answers(name, answer, kept):
    from tests.gateway.conftest import clean_text

    text = clean_text("Name <PERSON_1> at <ADDRESS_1>, tariff LT-1.", ORIGINALS)
    resolved = resolve_tokens({name: answer}, SPECS, text)
    assert resolved.get(name) == kept


def test_a_filled_personal_value_keeps_its_kind():
    merged = merge_answers(empty_bill(), {"consumer_name": "Murugan Selvaraj"}, BILL, Source.llm)
    assert merged["consumer_name"].kind == Kind.PERSON
