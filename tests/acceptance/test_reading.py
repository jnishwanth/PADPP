"""Reading each type of document: brief section 4.3."""

import io
import re
from dataclasses import replace

import openpyxl
import pytest

from synthetic.common import Truth, in_words
from synthetic.generate import Sample, make
from tests.acceptance.conftest import squash, visible
from tests.helpers import (
    assert_no_pii,
    assert_processed,
    digital,
    flat_fields,
    mask_aadhaar,
    mask_pan,
    page_texts,
    pdf_of,
    redraw,
    share_right,
    table_as,
    wrong_fields,
)
from tests.plugin import pending, req

TOKEN = re.compile(r"<[A-Z_]+_\d+>")


def one_line(words: str) -> str:
    return re.sub(r"\s+", " ", words)


# ---- STR: spreadsheets ----


def columns_of(body: dict) -> dict[str, dict]:
    return {column["name"]: column for column in body["extracted_fields"]["columns"]["value"]}


@req("STR-1")
@pending("Task 17")
@pytest.mark.parametrize("kind", ["csv", "xlsx", "json"])
def test_spreadsheets_are_read_with_no_llm(service, kind):
    sample = table_as(make("table_customers", 1), kind)
    body = service.upload(sample)
    assert (body["status"], body["document_type"]) == ("completed", "STRUCTURED_DATA")
    assert body["extracted_fields"]["row_count"]["value"] == sample.truth.fields["row_count"]
    assert list(columns_of(body)) == list(sample.truth.fields["columns"])
    assert service.prompts == []


@req("STR-1")
@pending("Task 17")
@pytest.mark.parametrize("kind", ["csv", "xlsx", "json"])
def test_no_spreadsheet_reaches_an_llm_even_when_the_rules_find_nothing(service, kind):
    service.forget_rule_results()
    service.upload(make("bill_bescom", 1))
    asked = len(service.prompts)
    assert asked, "with no rule results a bill should have been sent, so silence means something"

    sheet = table_as(make("table_customers", 1), kind)
    # Silence only means something if the spreadsheet was read.
    assert_processed(service.upload(sheet), sheet.truth, has_fields=False)
    assert len(service.prompts) == asked


def column_values(sample: Sample, heading: str) -> list[object]:
    headings, *rows = openpyxl.load_workbook(io.BytesIO(sample.data)).active.values
    return [row[headings.index(heading)] for row in rows]


@req("STR-2")
@pending("Task 17")
def test_columns_get_types_and_personal_ones_are_hidden(service):
    sample = make("table_customers", 1)
    body = service.upload(sample)
    columns = columns_of(body)
    assert {name: column["kind"] for name, column in columns.items()} == sample.truth.fields[
        "columns"
    ]
    types = {name: columns[name]["value_type"] for name in ("S.No", "Units", "Amount Due")}
    assert types | {"Connected On": columns["Connected On"]["value_type"]} == {
        "S.No": "int",
        "Units": "int",
        "Amount Due": "amount",
        "Connected On": "date",
    }
    assert_no_pii(visible(body), sample.truth)

    # The rest of each row is still there.
    rows = body["extracted_fields"]["rows"]["value"]
    units = list(columns).index("Units")
    assert [row[units] for row in rows] == column_values(sample, "Units")


@req("STR-2")
@pending("Task 17")
def test_personal_columns_with_unhelpful_headings_are_hidden(service):
    renamed = {"Customer Name": "ref1", "Aadhaar": "ref3"}  # ref2 already holds the PANs
    sample = table_as(make("table_customers", 1), "xlsx", rename=renamed)
    body = service.upload(sample)
    kinds = {name: column["kind"] for name, column in columns_of(body).items()}
    assert [kinds["ref1"], kinds["ref2"], kinds["ref3"]] == ["PERSON", "PAN", "AADHAAR"]
    assert_no_pii(visible(body), sample.truth)


@req("STR-2")
@pending("Task 17")
def test_aadhaar_numbers_stored_as_numbers_are_hidden(service):
    """Excel often keeps a long ID as a number, which it may show as 4.82177361094E+11."""
    sample = make("table_customers", 1)
    book = openpyxl.load_workbook(io.BytesIO(sample.data))
    for (cell,) in book.active.iter_rows(min_row=2, min_col=3, max_col=3):
        cell.value = int(cell.value.replace(" ", ""))
    file = io.BytesIO()
    book.save(file)
    body = service.upload(replace(sample, data=file.getvalue()))
    assert columns_of(body)["Aadhaar"]["kind"] == "AADHAAR"
    assert_no_pii(visible(body), sample.truth)


# ---- BILL: electricity bills ----

BILLS = ["bill_bescom", "bill_tangedco"]


@req("BILL-1")
@pytest.mark.parametrize("seed", range(1, 6))
@pytest.mark.parametrize("template", BILLS)
def test_digital_bills_match_the_correct_answers(read_once, template, seed):
    reading = read_once(make(template, seed))
    assert wrong_fields(reading.restored, reading.truth) == {}


# A board nobody has written rules for. Every label is its own.
DEMO_BOARD = {
    "board_name": "DEMO",
    "state": "Goa",
    "recognise": ["Demo Vidyut Vitaran Nigam"],
    "labels": {
        "consumer_number": ["Grahak Kramank"],
        "consumer_name": ["Grahak Naam"],
        "service_address": ["Aapurti Pata"],
        "billing_period_start": ["Avadhi Aarambh"],
        "billing_period_end": ["Avadhi Samapti"],
        "bill_date": ["Bill Dinank"],
        "due_date": ["Antim Dinank"],
        "units_consumed": ["Kharch Unit"],
        "previous_reading": ["Pichhli Reading"],
        "current_reading": ["Vartaman Reading"],
        "tariff_category": ["Dar Shreni"],
        "fixed_charges": ["Sthir Shulk"],
        "energy_charges": ["Urja Shulk"],
        "taxes": ["Vidyut Kar"],
        "other_charges": ["Anya Shulk"],
        "subsidy": ["Sahayata"],
        "arrears": ["Bakaya"],
        "total_amount": ["Kul Dey Rashi"],
    },
}
DEMO_VALUES = {
    "consumer_number": "0000771122",
    "consumer_name": "SANJIVANI BHOSALE",
    "service_address": "NO. 12/4, MANDOVI LANE, PANAJI - 403001",
    "billing_period_start": "01-09-2026",
    "billing_period_end": "30-09-2026",
    "bill_date": "02-10-2026",
    "due_date": "17-10-2026",
    "units_consumed": "178",
    "previous_reading": "10,234",
    "current_reading": "10,412",
    "tariff_category": "LTD-1",
    "fixed_charges": "120.00",
    "energy_charges": "845.50",
    "taxes": "76.10",
    "other_charges": "12.40",
    "subsidy": "-120.00",
    "arrears": "0.00",
    "total_amount": "934.00",
}


def demo_bill(copy: int) -> Sample:
    """A bill from the made-up board. Each copy has different bytes, so it is a new document."""
    labels = DEMO_BOARD["labels"]
    lines = [
        "Demo Vidyut Vitaran Nigam",
        "ELECTRICITY BILL",
        *[(labels[field][0], value) for field, value in DEMO_VALUES.items()],
        f"Energy in kWh. Copy {copy}. Made-up document for software testing.",
    ]
    fields = {
        "board_name": "DEMO",
        "state": "Goa",
        **DEMO_VALUES,
        "units_consumed": 178,
        "previous_reading": 10234,
        "current_reading": 10412,
    }
    for name in ("billing_period_start", "billing_period_end", "bill_date", "due_date"):
        day, month, year = fields[name].split("-")
        fields[name] = f"{year}-{month}-{day}"
    pii = [
        ("PERSON", DEMO_VALUES["consumer_name"]),
        ("ADDRESS", DEMO_VALUES["service_address"]),
        ("PINCODE", "403001"),
        ("CONSUMER_NO", DEMO_VALUES["consumer_number"]),
    ]
    # The truth holds these as the service writes them: dates as ISO text, amounts as text.
    return Sample("bill.pdf", pdf_of(*lines), Truth("EB_BILL", fields, pii, []))


@req("BILL-2")
def test_a_new_board_needs_only_one_yaml_file(service):
    unread = service.restore(service.upload(demo_bill(1))["document_id"])
    assert flat_fields(unread).get("board_name", {}).get("value") != "DEMO"

    service.add_board("demo", DEMO_BOARD)
    bill = demo_bill(2)
    body = service.upload(bill)
    assert wrong_fields(service.restore(body["document_id"]), bill.truth) == {}
    assert_no_pii(visible(body), bill.truth)


@req("BILL-3")
@pending("Task 15")
@pytest.mark.parametrize("seed", range(1, 4))
def test_scanned_bills_get_at_least_nine_fields_in_ten_right(read_once, seed):
    reading = read_once(make("bill_tangedco_scan", seed))
    assert share_right(reading.restored, reading.truth) >= 0.9, wrong_fields(
        reading.restored, reading.truth
    )
    found = [f for f in flat_fields(reading.restored).values() if f["value"] is not None]
    assert {field["source"] for field in found} == {"ocr_rule"}


# ---- DEED: sale deeds ----

# Both styles, before scanning, so a wrong answer is the rules' fault and not the OCR's.
DEEDS = [
    pytest.param((template, seed), id=f"{template}-{seed}")
    for template in ("deed_simple", "deed_multi_scan")
    for seed in (1, 2, 3)
]


@pytest.fixture(params=DEEDS)
def deed(request, read_once):
    return read_once(digital(*request.param))


@req("DEED-1")
@pending("Task 16")
def test_registration_details_match(deed):
    fields = ("document_number", "registration_date", "sub_registrar_office")
    assert wrong_fields(deed.restored, deed.truth, *fields) == {}


@req("DEED-2")
@pending("Task 16")
def test_every_seller_and_buyer_is_found_with_their_details(deed):
    assert wrong_fields(deed.restored, deed.truth, "sellers", "buyers") == {}

    seen = flat_fields(deed.seen)
    for name, value in deed.truth.fields.items():
        if name.endswith(".aadhaar"):
            assert seen[name]["value"] == mask_aadhaar(value)
        elif name.endswith(".pan"):
            assert seen[name]["value"] == mask_pan(value)
        elif name.endswith((".relation", ".age")):
            assert seen[name]["value"] == value
    assert_no_pii(visible(deed.seen), deed.truth)


@req("DEED-3")
@pending("Task 16")
def test_the_property_matches(deed):
    assert wrong_fields(deed.restored, deed.truth, "property") == {}
    # The assignment locks the whole property description (survey and plot number, extent,
    # village, taluk and district), so a viewer sees a token, a mask or nothing for each part.
    seen = flat_fields(deed.seen)
    for name, written in deed.truth.fields.items():
        if name.startswith("property.") and written is not None:
            shown = seen[name]["value"] if name in seen else None
            assert shown is None or squash(str(written)) not in squash(str(shown)), name
    assert_no_pii(visible(deed.seen), deed.truth)


@req("DEED-4")
@pending("Task 16")
def test_all_four_boundaries_are_found_with_neighbours_hidden(deed):
    assert wrong_fields(deed.restored, deed.truth, "boundaries") == {}

    private = [value for _, value in deed.truth.pii]
    for side in ("north", "south", "east", "west"):
        written = deed.truth.fields[f"boundaries.{side}"]
        shown = deed.seen["extracted_fields"]["boundaries"][side]["value"]
        if any(value in written for value in private):
            assert TOKEN.search(shown), f"{side}: {shown!r}"
        else:
            assert shown == written  # a road or a park is shown as written
    assert_no_pii(visible(deed.seen), deed.truth)


@req("DEED-5")
@pending("Task 16")
def test_the_sale_price_matches_and_agrees_with_its_words(deed):
    fields = ("sale_consideration", "consideration_in_words")
    assert wrong_fields(deed.restored, deed.truth, *fields) == {}
    assert "consideration_mismatch" not in [w["code"] for w in deed.seen["warnings"]]
    assert_no_pii(visible(deed.seen), deed.truth)


@req("DEED-5", "OUT-3")
@pending("Task 16")
@pytest.mark.parametrize("template", ["deed_simple", "deed_multi_scan"])
def test_a_price_whose_words_differ_gets_a_warning(service, template):
    price = int(digital(template, 1).truth.fields["sale_consideration"])
    deed = redraw(template, 1, {in_words(price): in_words(price + 9000)})
    deed.truth.fields["consideration_in_words"] = price + 9000
    body = service.upload(deed)
    warnings = [w for w in body["warnings"] if w["code"] == "consideration_mismatch"]
    assert len(warnings) == 1 and "sale_consideration" in warnings[0]["fields"]
    assert_no_pii(visible(body["warnings"]), deed.truth)


@req("DEED-6")
@pending("Task 16")
def test_stamp_duty_and_fee_match(deed):
    assert wrong_fields(deed.restored, deed.truth, "stamp_duty", "registration_fee") == {}
    assert_no_pii(visible(deed.seen), deed.truth)  # either would give the price away


@req("DEED-7")
@pending("Task 16")
def test_every_witness_is_found_and_hidden(deed):
    assert wrong_fields(deed.restored, deed.truth, "witnesses") == {}
    assert_no_pii(visible(deed.seen), deed.truth)


# ---- PUB: public notices ----

NOTICE_FIELDS = ("title", "issuing_authority", "date", "reference_number")


@req("PUB-1")
@pending("Task 18")
@pytest.mark.parametrize("seed", range(1, 4))
def test_notice_details_match_and_a_short_summary_is_written(read_once, seed):
    """The spy LLMs give no answer here, so the summary comes from the notice itself."""
    reading = read_once(make("notice_circular", seed))
    assert wrong_fields(reading.seen, reading.truth, *NOTICE_FIELDS) == {}
    summary = reading.seen["extracted_fields"]["summary"]
    assert summary["value"] and len(summary["value"].split()) <= 60
    assert summary["source"] == "deterministic"


def summary_reply(words: str):
    return lambda prompt, schema: dict.fromkeys(schema["properties"]) | {"summary": words}


@req("PUB-1")
@pending("Task 18")
def test_a_summary_from_the_llm_is_kept_and_marked(service):
    written = "Every registration office must keep a clean waiting room and drinking water."
    service.external_llm.replies = [summary_reply(written)]
    summary = service.upload(make("notice_circular", 1))["extracted_fields"]["summary"]
    assert summary["value"] == written and summary["source"] == "llm"


@req("PUB-1")
@pending("Task 18")
def test_a_long_summary_from_the_llm_is_cut_to_sixty_words(service):
    service.external_llm.replies = [summary_reply(" ".join(["Offices shall act."] * 30))]
    summary = service.upload(make("notice_circular", 1))["extracted_fields"]["summary"]
    assert 0 < len(summary["value"].split()) <= 60
    assert summary["source"] == "llm"  # cut, but still the model's, and marked so


@req("PUB-2")
@pending("Task 18")
def test_a_notice_with_nothing_personal_goes_out_as_written(service):
    notice = make("notice_circular", 1)
    assert service.upload(notice)["sensitivity_level"] == "PUBLIC"
    assert service.external_llm.prompts and service.local_llm.prompts == []
    sent = one_line(" ".join(service.external_llm.prompts))
    printed = one_line(" ".join(page_texts(notice.data)))
    opening = printed[printed.index("In exercise of the powers") : printed.index(" 1) ")]
    for words in (notice.truth.fields["title"], notice.truth.fields["reference_number"], opening):
        assert words in sent


@req("PUB-2")
@pending("Task 18")
def test_a_notice_naming_an_officer_goes_out_with_the_name_hidden(service):
    officer = "Sri. Basavaraj Hiremath, Under Secretary"
    notice = redraw(
        "notice_circular",
        1,
        {"come into effect at once.": f"come into effect at once. Queries go to {officer}."},
    )
    notice.truth.pii.append(("PERSON", "Basavaraj Hiremath"))

    assert service.upload(notice)["sensitivity_level"] == "INTERNAL"
    assert service.external_llm.prompts and service.local_llm.prompts == []
    for prompt in service.external_llm.prompts:
        assert_no_pii(prompt, notice.truth)
    assert "Queries go to" in " ".join(service.external_llm.prompts)  # the rest still goes
