"""Uploading and classifying: brief sections 4.1 and 4.2."""

import pytest

from synthetic.common import Truth
from synthetic.generate import Sample, make
from tests.acceptance.conftest import assert_error
from tests.helpers import (
    as_docx,
    as_image,
    assert_processed,
    digital,
    each_sample,
    joined,
    page_texts,
    pdf_of,
    redraw,
    table_as,
)
from tests.plugin import pending, req

# Each kind of file the brief names, the task that can read it, and a sample of it.
FILES = {
    "digital PDF": (9, lambda: make("bill_bescom", 1)),
    "scanned PDF": (15, lambda: make("bill_tangedco_scan", 1)),
    "PNG": (15, lambda: as_image(make("bill_tangedco_scan", 1), "PNG")),
    "JPG": (15, lambda: as_image(make("bill_tangedco_scan", 1), "JPEG")),
    "DOCX": (9, lambda: as_docx(digital("bill_bescom", 1))),
    "CSV": (17, lambda: table_as(make("table_customers", 1), "csv")),
    "XLSX": (17, lambda: make("table_customers", 1)),
    "JSON": (17, lambda: table_as(make("table_customers", 1), "json")),
}


def unrelated(*lines: str) -> Sample:
    return Sample("letter.pdf", pdf_of(*lines), Truth("UNKNOWN", {}, [], []))


SPORTS_DAY = unrelated(
    "Minutes of the annual sports day",
    "The relay race was won by the blue house, and the long jump by the green house.",
    "Prizes will be given out at assembly on Monday.",
)
# Names both kinds of document, but is neither.
MEETING = unrelated(
    "Residents' association: notice of the annual meeting",
    "Members who want a parking pass should bring their latest electricity bill",
    "or a copy of their sale deed to the meeting on Sunday at 10 am.",
)


# ---- ING: uploading ----


@req("ING-1")
@pytest.mark.parametrize(
    "kind",
    [
        pytest.param(kind, marks=pending(f"Task {task}") if task > 15 else ())
        for kind, (task, _) in FILES.items()
    ],
)
def test_every_kind_of_file_is_accepted_and_finishes(service, kind):
    sample = FILES[kind][1]()
    # Sent with no file ending, so the service has to tell the kind of file from what is in it.
    body = service.upload(sample, name="upload")
    assert body["status"] == "completed", body
    assert body["document_type"] == sample.truth.doc_type


@req("ING-2")
def test_upload_returns_an_id_at_once_and_the_work_happens_later(service):
    bill = make("bill_bescom", 1)
    reply = service.post(bill.data, bill.name)
    assert reply.status_code == 202
    document_id = reply.json()["document_id"]

    waiting = service.read(document_id)
    assert waiting["status"] == "queued" and not waiting.get("extracted_fields")
    service.work(document_id)
    assert service.read(document_id)["status"] == "completed"


@req("ING-2")
def test_an_unknown_id_is_not_found(service):
    reply = service.get("/documents/no-such-document")
    assert_error(reply, 404)


def _first_and_last_page_fields(sample: Sample) -> dict[str, object]:
    """The document number is printed only on page 1, and the witnesses only on page 5."""
    pages = page_texts(digital("deed_multi_scan", 1).data)
    fields = sample.truth.fields
    wanted = {"document_number": fields["document_number"]}
    wanted |= {f"witnesses.{n}": fields[f"witnesses.{n}"] for n in (0, 1)}
    assert len(pages) == 5
    assert [n for n, page in enumerate(pages) if wanted["document_number"] in page] == [0]
    assert [n for n, page in enumerate(pages) if wanted["witnesses.1"] in page] == [4]
    return wanted


@req("ING-3")
@pending("Task 16")
def test_a_five_page_scan_gives_fields_from_its_first_and_last_pages(read_once):
    reading = read_once(make("deed_multi_scan", 1))
    wanted = _first_and_last_page_fields(reading.sample)
    got = reading.restored["extracted_fields"]
    assert got["document_number"]["value"] == wanted["document_number"]
    assert [w["value"] for w in got["witnesses"]] == [wanted["witnesses.0"], wanted["witnesses.1"]]


@req("ING-3")
@pending("Task 16")
def test_a_pdf_whose_last_page_is_scanned_is_read_to_the_end(service):
    """Four digital pages, then one scanned page. Neither kind may be skipped."""
    scan, typed = make("deed_multi_scan", 1), digital("deed_multi_scan", 1)
    mixed = Sample("deed.pdf", joined((typed.data, [0, 1, 2, 3]), (scan.data, [4])), typed.truth)
    wanted = _first_and_last_page_fields(mixed)
    document_id = service.send(mixed)
    service.work(document_id)
    got = service.restore(document_id)["extracted_fields"]
    assert got["document_number"]["value"] == wanted["document_number"]
    assert [w["value"] for w in got["witnesses"]] == [wanted["witnesses.0"], wanted["witnesses.1"]]


# ---- CLS: classifying ----


@req("CLS-1")
@pytest.mark.parametrize("template", each_sample())
def test_every_sample_gets_its_type(read_once, template):
    sample = make(template, 1)
    assert read_once(sample).seen["document_type"] == sample.truth.doc_type


@req("CLS-1")
@pytest.mark.parametrize("letter", [SPORTS_DAY, MEETING], ids=["sports day", "meeting"])
def test_unrelated_text_is_unknown(read_once, letter):
    assert read_once(letter).seen["document_type"] == "UNKNOWN"


LEVELS = {"bill": "CONFIDENTIAL", "deed": "RESTRICTED", "table": "RESTRICTED", "notice": "PUBLIC"}


@req("CLS-2")
@pytest.mark.parametrize("template", each_sample())
def test_every_sample_gets_its_level(read_once, template):
    sample = make(template, 1)
    want = LEVELS[template.split("_")[0]]
    seen = read_once(sample).seen
    # An unknown document is RESTRICTED too, so the level alone proves nothing for a deed.
    assert_processed(seen, sample.truth)
    assert seen["sensitivity_level"] == want


@req("CLS-2")
@pending("Task 11")
def test_a_bill_holding_a_pan_rises_to_restricted(read_once):
    bill = redraw("bill_bescom", 1, add="PAN of the account holder: ABCDE1234F")
    assert read_once(bill).seen["sensitivity_level"] == "RESTRICTED"


@req("CLS-2")
def test_an_unknown_document_is_restricted(read_once):
    assert read_once(SPORTS_DAY).seen["sensitivity_level"] == "RESTRICTED"


@req("CLS-3")
@pending("Task 14")
def test_the_type_is_decided_before_any_llm_is_asked(service):
    service.forget_rule_results()
    body = service.upload(make("bill_bescom", 1))
    assert service.prompts, "with no rule results the LLM should have been asked"
    steps = [step["step"] for step in body["processing_trace"]]
    assert steps.index("classify") < steps.index("llm")
    assert body["document_type"] == "EB_BILL"


@req("CLS-3")
@pending("Task 14")
def test_an_unknown_document_never_reaches_an_llm(service):
    service.forget_rule_results()
    service.upload(make("bill_bescom", 1))
    asked = len(service.prompts)
    assert asked, "with no rule results the LLM should have been asked about the bill"

    for letter in (SPORTS_DAY, MEETING):
        assert service.upload(letter)["document_type"] == "UNKNOWN"
    assert len(service.prompts) == asked
