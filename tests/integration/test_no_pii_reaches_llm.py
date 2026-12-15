"""The proof that no personal value reaches any LLM, and that the proof itself can fail.

The spies write down every prompt and schema sent. `assert_no_pii` (tests/helpers.py) compares
them with the true personal values of each fake document, with case, spaces and punctuation
removed, and also looks for each part of a name of four letters or more.
"""

import json

import pytest

from padpp.models import DocType
from synthetic.generate import make
from tests.helpers import assert_no_pii, each_sample, redraw
from tests.ocr_models import needs_ocr, skip_without_ocr_models

# Spreadsheets never go to an LLM, and nor does the deed that tries to give it orders.
NEVER_SENT = {"table_customers", "deed_injection"}


def check_every_prompt(system, template) -> None:
    """Three versions of the sample. Every prompt and schema sent for each is checked against
    that version's truth. The scan may block a version (a value left in the text is caught at
    the last step), but at least one must be sent, or nothing was proved."""
    if needs_ocr(make(template, 1).data):
        skip_without_ocr_models()
    for seed in (1, 2, 3):
        sample = make(template, seed)
        before = len(system.spy.prompts)
        result = system.process(sample.data)
        assert result.document_type != DocType.UNKNOWN, "a document not read proves nothing"
        sent = zip(system.spy.prompts[before:], system.spy.schemas[before:], strict=True)
        for prompt, schema in sent:
            assert_no_pii(prompt + json.dumps(schema), sample.truth)
    if template in NEVER_SENT:
        assert system.spy.prompts == []
    else:
        assert system.spy.prompts, "the LLM was never asked, so this proves nothing"


@pytest.mark.parametrize("template", each_sample())
def test_no_personal_value_reaches_any_llm(template, system_with_models):
    """Every rule result forgotten, so the LLM is asked as much as possible and no value is
    hidden only because the rules read it. Then only the detectors and the last scan stand
    between the text and the LLM. Needs the detector models: without them a name or address
    that no label points to is found by nothing (the service then sends nothing at all, as
    test_no_detector_model_means_no_llm shows)."""
    system_with_models.forget_rule_results()
    check_every_prompt(system_with_models, template)


@pytest.mark.parametrize("template", each_sample())
def test_no_personal_value_reaches_any_llm_without_the_models(template, system):
    """Every rule result forgotten but the personal ones, which become known values. With no
    model loaded, the ID shapes, the context words, the known values and the last scan must
    block every leak while the LLM is asked for every other field."""
    system.forget_rule_results(keep_personal=True)
    check_every_prompt(system, template)


def test_the_proof_can_fail(system):
    """With every guard that reads the text taken out, a real leak reaches the spy, and the
    check catches it. A proof that could not fail would prove nothing."""
    bill = make("bill_bescom", 1)
    system.disable_detectors_and_scan()
    system.forget_rule_results()  # a gap, so the LLM is asked
    system.process(bill.data)
    assert system.spy.prompts
    with pytest.raises(AssertionError):
        assert_no_pii(system.spy.prompts[0], bill.truth)


def llm_step(result) -> dict:
    [step] = [step for step in result.trace if step["step"] == "llm"]
    return step


def planted(what: str):
    """A bill with a value the detectors will be made to miss, inside the address, which the
    rules forget, so the LLM is asked about the text that holds it. As GW-3 does."""
    bill = make("bill_bescom", 1)
    name, address = bill.truth.fields["consumer_name"], bill.truth.fields["service_address"]
    number = bill.truth.fields["consumer_number"]
    if what == "name":
        swap, value, forget = f"C/O {name}, {address}", name, ["service_address"]
    elif what == "pan":
        swap, value, forget = f"{address}, PAN ABCDE1234F", "ABCDE1234F", ["service_address"]
    else:
        swap, value = f"{address}, A/c {number}", number
        forget = ["service_address", "consumer_number"]
    bill = redraw("bill_bescom", 1, {address: swap})
    if value == "ABCDE1234F":
        bill.truth.pii.append(("PAN", value))
    return bill, value, forget


@pytest.mark.parametrize("what", ["name", "pan", "long number"])
def test_a_value_the_detectors_missed_is_stopped_by_the_scan(system, what):
    """The name is caught because the rules read it elsewhere (a known value), the PAN by its
    shape, and the consumer number because it is a long number nobody explained."""
    bill, value, forget = planted(what)
    system.forget_rule_results(*forget)
    system.blind_detectors_to(value)
    result = system.process(bill.data)
    # The outcome says it was the scan: the bill was ready to go, and only the scan stopped it.
    assert llm_step(result)["outcome"] == "blocked_scan"
    assert llm_step(result)["used"] is False
    assert system.spy.prompts == []


def test_good_bill_never_calls_the_llm(system):
    result = system.process(make("bill_bescom", 1).data)
    assert system.spy.prompts == []
    assert llm_step(result)["used"] is False


def test_no_detector_model_means_no_llm(system):
    system.finder.ready = False
    system.forget_rule_results("tariff_category", "taxes")
    result = system.process(make("bill_bescom", 1).data)
    assert system.spy.prompts == []
    assert llm_step(result)["used"] is False
    assert "pii_detection_unavailable" in [w.code for w in result.warnings]
