import pytest

from padpp.confidence import (
    ASK_LLM,
    LLM_CAP,
    REVIEW,
    after_checks,
    base_confidence,
    gaps,
)
from padpp.doctypes.base import FieldSpec, Handler
from padpp.models import Field, Issue, Source


def test_the_three_lines_have_the_values_the_design_gives():
    assert (ASK_LLM, REVIEW, LLM_CAP) == (0.6, 0.75, 0.7)


def test_digital_text_starts_at_ninety_five_whatever_the_word_confidence():
    assert base_confidence(Source.deterministic, 1.0) == 0.95
    assert base_confidence(Source.deterministic, 0.2) == 0.95


@pytest.mark.parametrize("word", [1.0, 0.9, 0.5])
def test_ocr_text_is_ninety_percent_of_the_word_confidence(word):
    assert base_confidence(Source.ocr_rule, word) == pytest.approx(0.9 * word)


@pytest.mark.parametrize("source", [Source.llm, Source.local_model])
def test_an_llm_answer_never_goes_above_the_cap(source):
    assert base_confidence(source, 1.0) == LLM_CAP
    assert base_confidence(source, 0.4) == 0.4


@pytest.mark.parametrize("source", list(Source))
def test_confidence_stays_between_zero_and_one(source):
    assert 0.0 <= base_confidence(source, -3) <= 1.0
    assert 0.0 <= base_confidence(source, 7) <= 1.0


def test_failed_check_drops_below_the_llm_line():
    f = after_checks(
        {"units_consumed": Field(254, 0.95, Source.deterministic)},
        [Issue("units_mismatch", ("units_consumed",))],
    )
    assert f["units_consumed"].confidence < ASK_LLM and f["units_consumed"].needs_review


def test_a_failed_check_multiplies_by_point_five_five():
    f = after_checks({"a": Field(1, 0.95, Source.deterministic)}, [Issue("total_mismatch", ("a",))])
    assert f["a"].confidence == pytest.approx(0.95 * 0.55)


def test_a_field_in_two_failed_checks_is_lowered_once():
    f = after_checks(
        {"a": Field(1, 0.95, Source.deterministic)},
        [Issue("x", ("a",)), Issue("y", ("a",))],
    )
    assert f["a"].confidence == pytest.approx(0.95 * 0.55)


def test_only_the_fields_a_check_names_are_lowered():
    fields = {
        "a": Field(1, 0.95, Source.deterministic),
        "b": Field(2, 0.95, Source.deterministic),
    }
    out = after_checks(fields, [Issue("total_mismatch", ("a",))])
    assert out["b"] == fields["b"]
    assert fields["a"].confidence == 0.95, "the fields that came in are not changed"


def test_a_warning_asks_for_a_look_but_does_not_lower_confidence():
    f = after_checks(
        {"previous_reading": Field(99980, 0.95, Source.deterministic)},
        [Issue("meter_went_backwards", ("previous_reading",))],
    )
    assert f["previous_reading"].confidence == 0.95 and f["previous_reading"].needs_review


def test_a_value_the_rules_are_only_fairly_sure_of_is_flagged_for_review():
    f = after_checks({"a": Field(1, 0.7, Source.ocr_rule)}, [])
    assert f["a"].needs_review
    assert not after_checks({"a": Field(1, 0.95, Source.deterministic)}, [])["a"].needs_review


def test_a_missing_value_is_not_flagged_by_after_checks():
    # Its absence is reported by gaps(), not as a doubtful value.
    assert not after_checks({"a": Field(None, 0.0, Source.deterministic)}, [])["a"].needs_review


def test_a_check_naming_a_field_that_is_not_there_is_ignored():
    assert after_checks({}, [Issue("x", ("ghost",))]) == {}


class FakeHandler(Handler):
    fields = (
        FieldSpec("must", "text"),
        FieldSpec("also_must", "int"),
        FieldSpec("maybe", "text", required=False),
        FieldSpec("never_charged", "amount"),
    )

    def not_charged(self, fields):
        return frozenset({"never_charged"})


def _fields(**values):
    out = {s.name: Field(None, 0.0, Source.deterministic) for s in FakeHandler.fields}
    for name, (value, confidence) in values.items():
        out[name] = Field(value, confidence, Source.deterministic)
    return out


def test_gaps_lists_required_fields_that_are_missing():
    assert gaps(_fields(must=("x", 0.95)), FakeHandler()) == ["also_must"]


def test_gaps_lists_required_fields_below_the_llm_line():
    f = _fields(must=("x", 0.59), also_must=(4, 0.6))
    assert gaps(f, FakeHandler()) == ["must"]


def test_gaps_skips_optional_fields_and_fields_the_board_never_charges():
    f = _fields(must=("x", 0.95), also_must=(4, 0.95))
    assert gaps(f, FakeHandler()) == []


def test_a_handler_that_keeps_the_default_not_charged_has_none():
    class Plain(Handler):
        fields = (FieldSpec("must", "text"),)

    assert gaps({"must": Field(None, 0.0, Source.deterministic)}, Plain()) == ["must"]
