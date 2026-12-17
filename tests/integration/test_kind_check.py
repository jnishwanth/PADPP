"""A document the keywords typed, whose rules left required fields empty, may be one the type
does not cover: a gift deed has a sale deed's words. The local model is asked whether it is of
that type; only a plain "no" moves it to GENERIC (generic.py), which is RESTRICTED. Anything else
leaves it as the keywords typed it.
"""

import pathlib

import pytest

from tests.helpers import pdf_of
from tests.integration.conftest import _system

DONOR, DONEE = "MURUGESAN K", "KAVITHA R"
# Words of a sale deed (schedule of property, sub-registrar, stamp duty, hereinafter, witnesseth),
# but a gift: no price, no vendor, no purchaser.
GIFT = pdf_of(
    "GIFT SETTLEMENT DEED",
    "This deed is made on 14 November 2026 before the Sub-Registrar, Hosur.",
    f"{DONOR}, hereinafter the donor, gives to {DONEE}, hereinafter the donee,",
    "out of love and affection, the property in the schedule of property below.",
    "Witnesseth that the donor is the absolute owner. Stamp duty paid Rs 32,400.",
    "SCHEDULE OF PROPERTY: Plot 13, Gandhi Street, bounded on the north by a road.",
)


@pytest.fixture
def local(env, clock, fake_finder, monkeypatch):
    env = env | {"PADPP_LOCAL_LLM_URL": "http://127.0.0.1:9/v1", "PADPP_LOCAL_LLM_MODEL": "m"}
    system = _system(env, clock, fake_finder, monkeypatch)
    system.name_model_finds(DONOR, DONEE)
    return system


def answering(is_it, kind="gift settlement deed", fields=()):
    """The local model: `is_it` to the confirm question, a kind and fields to discover."""

    def answer(prompt):
        if "Say whether it is" in prompt:
            return {"is_it": is_it}
        if '"kind"' in prompt:
            return {"kind": kind, "fields": list(fields)}
        return {}

    return answer


def confirm_prompts(system):
    return [p for p in system.spy.prompts if "Say whether it is" in p]


def test_the_keywords_take_it_for_a_sale_deed_without_a_local_model(system):
    result = system.process(GIFT)
    assert str(result.document_type) == "SALE_DEED"
    assert result.validation_errors and confirm_prompts(system) == []


def test_a_plain_no_moves_it_to_generic(local):
    local.spy.answer = answering("no", fields=[{"name": "place", "value": "Hosur"}])
    result = local.process(GIFT)
    assert str(result.document_type) == "GENERIC"
    assert str(result.sensitivity) == "RESTRICTED"
    assert result.fields["document_kind"].value == "gift settlement deed"
    assert result.fields["place"].token  # hidden from viewers
    assert all(field.needs_review for field in result.fields.values())
    assert not result.validation_errors
    # Only the local model was asked, and it never saw a name.
    assert set(local.spy.zones) == {"local"}
    assert all(DONOR not in p and DONEE not in p for p in local.spy.prompts)
    # The question names the type it was taken for, from our own words.
    assert "deed that sells property for a price" in confirm_prompts(local)[0]


def test_the_vault_holds_only_the_generic_reading(local):
    local.spy.answer = answering("no", fields=[{"name": "place", "value": "Hosur"}])
    result = local.process(GIFT)
    originals = local.services.vault.load(result.document_id)
    assert result.fields["place"].token in originals
    assert DONOR in originals.values()


@pytest.mark.parametrize("is_it", ["yes", "unsure", "No", "no, it is a gift", None, 0])
def test_anything_but_a_plain_no_keeps_the_type(local, is_it):
    local.spy.answer = answering(is_it)
    result = local.process(GIFT)
    assert str(result.document_type) == "SALE_DEED"
    assert confirm_prompts(local)


def test_a_no_with_no_kind_after_it_leaves_it_unknown(local):
    local.spy.answer = answering("no", kind=None)
    result = local.process(GIFT)
    assert str(result.document_type) == "UNKNOWN" and str(result.sensitivity) == "RESTRICTED"
    assert result.fields == {}


def test_a_model_that_is_down_keeps_the_type(local):
    local.spy.fail = True
    assert str(local.process(GIFT).document_type) == "SALE_DEED"


def test_a_document_whose_rules_found_everything_is_not_asked(local):
    bill = (pathlib.Path(__file__).parents[2] / "samples" / "bill_bescom.pdf").read_bytes()
    local.spy.answer = answering("no")
    result = local.process(bill)
    assert str(result.document_type) == "EB_BILL" and not result.validation_errors
    assert confirm_prompts(local) == []


def test_a_bill_with_dates_is_asked_and_not_blocked(local):
    # The question's text keeps the dates and amounts the rules read, as the fill's does: the
    # last scan refuses a long number nobody explained, and a bill's dates are eight digits.
    bill = (pathlib.Path(__file__).parents[2] / "samples/layouts/07_apspdcl.pdf").read_bytes()
    local.spy.answer = answering("yes")
    result = local.process(bill)
    assert str(result.document_type) == "EB_BILL" and result.validation_errors
    assert confirm_prompts(local)
    confirm = next(step for step in result.trace if step["step"] == "confirm")
    assert confirm["confirm_outcome"] == "ok"


def test_a_blocked_prompt_logs_why_but_no_value(local, capsys):
    from padpp.gateway import gateway
    from padpp.gateway.scan import ScanHit
    from padpp.models import Kind

    hit = ScanHit("name_part", Kind.PERSON)
    local._patch.setattr(gateway, "scan_prompt", lambda prompt, text: [hit])
    local.spy.answer = answering("no")
    local.process(GIFT)
    logged = [line for line in capsys.readouterr().err.splitlines() if "llm_scan_blocked" in line]
    assert logged and all('"error": "name_part:PERSON"' in line for line in logged)
    assert all(DONOR not in line and "Hosur" not in line for line in logged)
