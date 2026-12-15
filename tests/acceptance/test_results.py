"""What a reply holds: brief section 4.6."""

import re
from decimal import Decimal

import pytest

from synthetic.common import rupees
from synthetic.generate import make
from tests.acceptance.conftest import visible
from tests.helpers import assert_no_pii, digital, each_sample, flat_fields, redraw, wrong_fields
from tests.plugin import pending, req

SHAPE = {
    "document_id",
    "status",
    "document_type",
    "sensitivity_level",
    "extracted_fields",
    "warnings",
    "validation_errors",
    "processing_trace",
}
TYPES = {"EB_BILL", "SALE_DEED", "STRUCTURED_DATA", "PUBLIC_NOTICE", "UNKNOWN"}
LEVELS = {"PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED"}
SOURCES = {"deterministic", "ocr_rule", "llm", "local_model"}
TOKEN = re.compile(r"<[A-Z_]+_\d+>")

# Fields that are not private, so a viewer must see them. A reply that hid everything would
# hold no personal value, and must not pass for that.
OPEN = {
    "EB_BILL": [
        "board_name",
        "billing_period_start",
        "billing_period_end",
        "bill_date",
        "due_date",
        "units_consumed",
        "total_amount",
    ],
    # The whole property description is locked, taluk and district too.
    "SALE_DEED": ["document_number", "registration_date"],
    "STRUCTURED_DATA": ["row_count"],
    "PUBLIC_NOTICE": ["title", "issuing_authority", "date", "reference_number"],
}


def llm_step(body: dict) -> dict:
    [step] = [step for step in body["processing_trace"] if step["step"] == "llm"]
    return step


def codes(body: dict) -> list[str]:
    return [warning["code"] for warning in body["warnings"]]


# ---- OUT-1: the published shape, hidden by default ----


@req("OUT-1")
@pytest.mark.parametrize("template", each_sample())
def test_the_reply_fits_the_published_shape_and_holds_no_personal_value(read_once, template):
    reading = read_once(make(template, 1))
    body = reading.seen
    assert set(body) in (SHAPE, SHAPE | {"error"}) and body.get("error") is None
    assert body["status"] == "completed"
    assert body["document_type"] in TYPES and body["sensitivity_level"] in LEVELS
    for name, field in flat_fields(body).items():
        assert set(field) == {"value", "confidence", "source", "needs_review"}, name
    for problem in body["warnings"] + body["validation_errors"]:
        assert set(problem) == {"code", "fields"} and re.fullmatch(r"[a-z_]+", problem["code"])
    assert body["processing_trace"] and all("step" in step for step in body["processing_trace"])

    assert_no_pii(visible(body), reading.truth)
    seen = flat_fields(body)
    for name in OPEN[reading.truth.doc_type]:
        if reading.truth.fields[name] is not None:
            shown = seen[name]["value"]
            assert shown is not None and not TOKEN.search(str(shown)), name


# ---- OUT-2: confidence and source on every field ----


@req("OUT-2")
@pytest.mark.parametrize("template", each_sample())
def test_every_field_has_a_confidence_and_a_source(read_once, template):
    fields = flat_fields(read_once(make(template, 1)).seen)
    assert fields
    for name, field in fields.items():
        confidence = field["confidence"]
        assert type(confidence) in (int, float) and 0 <= confidence <= 1, name
        assert field["source"] in SOURCES, name
        assert type(field["needs_review"]) is bool, name
        if field["value"] is not None and confidence < 0.75:
            assert field["needs_review"], name


# ---- OUT-3: warnings for sums that don't add up ----

BILLS = ["bill_bescom", "bill_tangedco"]


def total_printed_as(template: str, total: Decimal):
    """Seed 1 of a bill, with its total changed everywhere it is printed."""
    old = digital(template, 1).truth.fields["total_amount"]
    swap = {rupees(old): rupees(total)}
    if template == "bill_tangedco":
        swap[f"Rs. {rupees(old, paise=False)}/-"] = f"Rs. {rupees(total, paise=False)}/-"
    bill = redraw(template, 1, swap)
    bill.truth.fields["total_amount"] = total
    return bill


def sum_of_lines(template: str) -> Decimal:
    fields = digital(template, 1).truth.fields
    parts = ("fixed_charges", "energy_charges", "taxes", "other_charges", "subsidy", "arrears")
    return sum((fields[part] or Decimal(0) for part in parts), Decimal(0))


@req("OUT-3")
@pending("Task 9")
@pytest.mark.parametrize("template", BILLS)
def test_a_right_bill_gets_no_warning(read_once, template):
    assert read_once(make(template, 1)).seen["warnings"] == []


@req("OUT-3")
@pending("Task 9")
@pytest.mark.parametrize("template", BILLS)
def test_units_that_are_not_current_less_previous_get_a_warning(service, template):
    units = digital(template, 1).truth.fields["units_consumed"]
    bill = redraw(template, 1, {str(units): str(units + 9)})
    bill.truth.fields["units_consumed"] = units + 9
    body = service.upload(bill)
    assert codes(body) == ["units_mismatch"]
    assert "units_consumed" in body["warnings"][0]["fields"]


@req("OUT-3")
@pending("Task 9")
@pytest.mark.parametrize("template", BILLS)
@pytest.mark.parametrize(
    "off_by,warned", [("1.00", False), ("-1.00", False), ("1.01", True), ("40.00", True)]
)
def test_a_total_more_than_a_rupee_from_the_sum_gets_a_warning(service, template, off_by, warned):
    """Real bills round the total to a whole rupee, so up to 1.00 either way is allowed."""
    bill = total_printed_as(template, sum_of_lines(template) + Decimal(off_by))
    body = service.upload(bill)
    assert ("total_mismatch" in codes(body)) == warned
    assert "units_mismatch" not in codes(body)


@req("OUT-3")
@pending("Task 9")
def test_two_problems_get_two_warnings(service):
    units = digital("bill_bescom", 1).truth.fields["units_consumed"]
    total = digital("bill_bescom", 1).truth.fields["total_amount"]
    bill = redraw("bill_bescom", 1, {str(units): str(units + 9), rupees(total): "1,500.00"})
    bill.truth.fields |= {"units_consumed": units + 9, "total_amount": Decimal("1500.00")}
    assert sorted(codes(service.upload(bill))) == ["total_mismatch", "units_mismatch"]


# ---- OUT-4: a trace of the steps and of LLM use ----


@req("OUT-4")
@pending("Task 14")
def test_the_trace_lists_each_step_and_whether_and_how_an_llm_was_used(service):
    bill = make("bill_bescom", 1)
    body = service.upload(bill)
    steps = [step["step"] for step in body["processing_trace"]]
    assert {"read", "classify", "rules", "check", "clean", "llm"} <= set(steps)
    order = [steps.index(step) for step in ("read", "classify", "rules", "clean", "llm")]
    assert order == sorted(order)
    assert llm_step(body)["used"] is False

    service.forget_rule_results("tariff_category")
    other = make("bill_bescom", 2)
    body = service.upload(other)
    step = llm_step(body)
    assert step["used"] is True and step["model"] == service.external_llm.name
    assert step["policy"] == "confidential_cleaned_text" and step["outcome"] == "not_found"
    assert_no_pii(visible(body["processing_trace"]), other.truth)


# ---- OUT-5: real values only for those allowed ----


@req("OUT-5")
@pending("Task 9")
def test_only_a_privileged_user_gets_real_values_and_each_use_is_logged(service):
    bill = make("bill_bescom", 1)
    document_id = service.upload(bill)["document_id"]
    url = f"/documents/{document_id}?rehydrate=true"

    refused = service.get(url, "viewer")
    assert refused.status_code == 403 and set(refused.json()) == {"error"}
    assert_no_pii(refused.text, bill.truth)
    assert service.get(url, None).status_code in (401, 403)
    assert service.http.get(url, headers={"X-API-Key": "not-a-key"}).status_code in (401, 403)

    restored = service.restore(document_id)
    wanted = ("consumer_name", "consumer_number", "service_address")
    assert wrong_fields(restored, bill.truth, *wanted) == {}

    uses = [line for line in service.logs() if line.get("event") == "rehydrate"]
    assert [(line["document_id"], line["role"]) for line in uses] == [(document_id, "privileged")]
    assert_no_pii(visible(uses), bill.truth)
