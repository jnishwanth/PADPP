import json
from contextlib import closing

import pytest

from padpp.models import DocType, Sensitivity
from padpp.pipeline import Pipeline, StepFailed
from padpp.readers.base import ReadError
from padpp.results import rehydrate
from synthetic.generate import make
from tests.helpers import assert_no_pii

NAME = "Murugan bill.pdf"


def submit(services, sample, name=NAME):
    """What the upload route does, so a test can run the pipeline without the web."""
    from padpp.api.uploads import accept

    return accept(services, sample.data, name).document_id


def test_a_bill_goes_through_the_five_steps(services):
    sample = make("bill_bescom", 1)
    result = Pipeline(services).process(submit(services, sample))
    assert result.document_type == DocType.EB_BILL
    assert result.sensitivity == Sensitivity.CONFIDENTIAL
    assert [step["step"] for step in result.trace] == [
        "read",
        "classify",
        "rules",
        "check",
        "clean",
    ]
    assert all(isinstance(step["ms"], int) for step in result.trace)
    assert result.trace[0]["pages"] == 1
    assert result.trace[1]["document_type"] == "EB_BILL"


def test_only_fields_with_a_kind_are_hidden(services):
    sample = make("bill_bescom", 1)
    result = Pipeline(services).process(submit(services, sample))
    fields = result.fields
    assert fields["consumer_name"].value == "<PERSON_1>"
    assert fields["service_address"].value == "<ADDRESS_1>"
    assert fields["consumer_number"].value == "<CONSUMER_NO_1>"
    assert fields["consumer_name"].token == "<PERSON_1>"
    assert fields["units_consumed"].value == sample.truth.fields["units_consumed"]
    assert fields["units_consumed"].token is None
    assert fields["total_amount"].value == f"{sample.truth.fields['total_amount']:.2f}"
    assert_no_pii(json.dumps(result.to_json()), sample.truth)


def test_values_are_written_as_the_results_contract_says(services):
    sample = make("bill_bescom", 1)
    fields = Pipeline(services).process(submit(services, sample)).fields
    assert fields["bill_date"].value == sample.truth.fields["bill_date"].isoformat()  # ISO text
    assert isinstance(fields["total_amount"].value, str)  # text with two decimals
    assert fields["total_amount"].value.count(".") == 1
    assert len(fields["total_amount"].value.split(".")[1]) == 2
    assert type(fields["units_consumed"].value) is int
    assert fields["consumer_name"].source == "deterministic"


def test_the_vault_holds_what_was_hidden(services):
    sample = make("bill_bescom", 1)
    document_id = submit(services, sample)
    result = Pipeline(services).process(document_id)
    originals = services.vault.load(document_id)
    assert originals["<PERSON_1>"] == sample.truth.fields["consumer_name"]
    restored = rehydrate(result, originals)
    assert restored.fields["service_address"].value == sample.truth.fields["service_address"]


def test_a_failed_check_becomes_a_warning_and_lowers_confidence(services):
    from tests.helpers import digital, redraw

    units = digital("bill_bescom", 1).truth.fields["units_consumed"]
    sample = redraw("bill_bescom", 1, {str(units): str(units + 9)})
    result = Pipeline(services).process(submit(services, sample))
    assert [w.code for w in result.warnings] == ["units_mismatch"]
    assert result.fields["units_consumed"].confidence < 0.6
    assert result.fields["units_consumed"].needs_review


def test_missing_required_fields_are_listed_as_validation_errors(services):
    from tests.helpers import digital, redraw

    due = digital("bill_bescom", 1).truth.fields["due_date"]
    sample = redraw("bill_bescom", 1, {due.strftime("%d-%m-%Y"): "see the counter"})
    result = Pipeline(services).process(submit(services, sample))
    [problem] = result.validation_errors
    assert problem.code == "required_field_missing" and "due_date" in problem.fields
    assert result.fields["due_date"].value is None


def test_an_unknown_document_is_restricted_and_has_no_fields(services, tools):
    from synthetic.common import Truth
    from synthetic.generate import Sample
    from tests.helpers import pdf_of

    letter = Sample(
        "l.pdf", pdf_of("Minutes of the annual sports day"), Truth("UNKNOWN", {}, [], [])
    )
    result = Pipeline(services).process(submit(services, letter))
    assert result.document_type == DocType.UNKNOWN
    assert result.sensitivity == Sensitivity.RESTRICTED
    assert result.fields == {} and result.warnings == []
    assert [step["step"] for step in result.trace] == ["read", "classify"]


def test_an_unreadable_file_raises_its_code_only(services):
    sample = make("bill_bescom", 1)
    broken = type(sample)(sample.name, sample.data[: len(sample.data) // 2], sample.truth)
    with pytest.raises(ReadError) as error:
        Pipeline(services).process(submit(services, broken))
    assert error.value.code == "damaged_file"


def test_a_crash_in_a_step_names_the_step_and_the_error_type_only(services, monkeypatch):
    from padpp.doctypes.eb_bill.handler import EbBill

    def boom(self, doc):
        raise ValueError("bad line Murugan Selvaraj 12 Gandhi Road")

    monkeypatch.setattr(EbBill, "extract", boom)
    sample = make("bill_bescom", 1)
    with pytest.raises(StepFailed) as failed:
        Pipeline(services).process(submit(services, sample))
    assert (failed.value.step, failed.value.error) == ("rules", "ValueError")
    assert "Murugan" not in str(failed.value) and failed.value.__cause__ is None


def test_running_again_replaces_the_old_vault_entries(services):
    sample = make("bill_bescom", 1)
    document_id = submit(services, sample)
    first = Pipeline(services).process(document_id)
    again = Pipeline(services).process(document_id)
    assert again.fields == first.fields
    with closing(services.db.connect()) as conn:
        (count,) = conn.execute(
            "SELECT count(*) FROM vault WHERE document_id = ?", (document_id,)
        ).fetchone()
    assert count == len(services.vault.load(document_id)) == 3


def test_a_type_the_service_does_not_know_stays_unknown(services, monkeypatch):
    monkeypatch.setattr(services, "handlers", {})
    result = Pipeline(services).process(submit(services, make("bill_bescom", 1)))
    assert result.document_type == DocType.UNKNOWN


class SeesNothing:
    """An OCR engine that finds no words, as on a blank or unreadable picture."""

    name = "sees-nothing"
    languages = frozenset({"en"})

    def read_words(self, image, language):
        from padpp.readers.base import PageWords

        return PageWords(float(image.shape[1]), float(image.shape[0]), [])


def blank_png() -> bytes:
    import io

    from PIL import Image

    file = io.BytesIO()
    Image.new("L", (600, 800), 255).save(file, "PNG")
    return file.getvalue()


def test_a_page_that_gave_no_text_is_flagged_not_silently_empty(services):
    from dataclasses import replace

    from synthetic.common import Truth
    from synthetic.generate import Sample

    services.tools = replace(services.tools, ocr_engine=SeesNothing())
    sample = Sample("scan.png", blank_png(), Truth("UNKNOWN", {}, [], []))
    result = Pipeline(services).process(submit(services, sample))
    assert [(w.code, w.fields) for w in result.warnings] == [("page_not_read", ())]
    assert result.trace[0]["unread_pages"] == 1


def test_a_page_with_text_has_no_unread_page_warning(services):
    result = Pipeline(services).process(submit(services, make("bill_bescom", 1)))
    assert "page_not_read" not in [w.code for w in result.warnings]
    assert result.trace[0]["unread_pages"] == 0
