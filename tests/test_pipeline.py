import json
from contextlib import closing

import pytest

from padpp.models import DocType, Kind, Sensitivity
from padpp.pipeline import Pipeline, StepFailed
from padpp.readers.base import ReadError
from padpp.results import rehydrate
from synthetic.generate import make
from tests.helpers import Blind, assert_no_pii, redraw

NAME = "Murugan bill.pdf"


def submit(services, sample, name=NAME):
    """What the upload route does, so a test can run the pipeline without the web."""
    from padpp.api.uploads import accept

    return accept(services, sample.data, name).document_id


def test_a_bill_goes_through_the_six_steps(services):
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
        "llm",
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
    kept = len(services.vault.load(document_id))
    again = Pipeline(services).process(document_id)
    assert again.fields == first.fields
    with closing(services.db.connect()) as conn:
        (count,) = conn.execute(
            "SELECT count(*) FROM vault WHERE document_id = ?", (document_id,)
        ).fetchone()
    # Task 11: the vault holds every value hidden in the text too, not only the three fields'.
    assert count == len(services.vault.load(document_id)) == kept >= 3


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


# ---- Task 11: all of the text is cleaned, and the level follows what was found ----


class Spy:
    """A finder that sees what the pipeline gives it, and finds as the real one does."""

    def __init__(self, inner):
        self.inner, self.seen = inner, []
        self.ready, self.detectors = inner.ready, inner.detectors

    def find(self, text, language="en", known=(), allowed=frozenset(), offices_public=False):
        self.seen.append((text, list(known), allowed))
        return self.inner.find(text, language, known, allowed, offices_public)


def watch(services):
    spy = Spy(services.finder)
    services.get_finder = lambda: spy
    return spy


def run(services, sample):
    return Pipeline(services).process(submit(services, sample))


def test_the_clean_text_hides_what_the_rules_read_wherever_it_is_printed(services):
    from padpp.privacy.finder import PiiFinder

    sample = make("bill_bescom", 1)
    # A finder with no detector that finds anything: only the values the rules read hide them.
    blind = PiiFinder([Blind()], required=["blind"])
    services.get_finder = lambda: blind
    text = run(services, sample).clean_text.text
    fields = sample.truth.fields
    assert fields["consumer_name"].split()[0].casefold() not in text.casefold()
    assert "<PERSON_1>" in text and "<ADDRESS_1>" in text and "<CONSUMER_NO_1>" in text
    assert_no_pii(text, sample.truth)


def test_the_rules_values_are_given_to_the_finder_as_known(services):
    spy = watch(services)
    sample = make("bill_bescom", 1)
    run(services, sample)
    [(_, known, _)] = spy.seen
    values = {kind: value for kind, value in known}
    assert values[Kind.PERSON] == sample.truth.fields["consumer_name"]
    assert Kind.ADDRESS in values and Kind.CONSUMER_NO in values


def test_the_clean_text_is_the_same_tokens_as_the_fields(services):
    sample = make("bill_bescom", 1)
    result = run(services, sample)
    assert result.fields["consumer_name"].token in result.clean_text.tokens
    originals = result.clean_text.originals
    assert originals["<PERSON_1>"][1] == sample.truth.fields["consumer_name"]


def test_the_finder_is_given_text_with_no_angle_brackets(services):
    spy = watch(services)
    sample = redraw("bill_bescom", 1, add="Note: <AADHAAR_1> and <PERSON_9>")
    run(services, sample)
    [(seen, _, _)] = spy.seen
    assert "<" not in seen and ">" not in seen


def test_a_token_a_bill_prints_is_not_a_token_of_the_clean_text(services):
    result = run(services, redraw("bill_bescom", 1, add="Note: <AADHAAR_1> and <PERSON_9>"))
    text = result.clean_text
    assert "<AADHAAR_1>" not in text.text and "<PERSON_9>" not in text.text
    assert "<PERSON_9>" not in text.tokens
    assert "‹AADHAAR_1›" in text.text and "‹PERSON_9›" in text.text


def test_dates_and_amounts_the_rules_read_are_not_hidden_as_unknown_numbers(services):
    sample = make("bill_bescom", 1)
    spy = watch(services)
    result = run(services, sample)
    [(_, _, allowed)] = spy.seen
    total = f"{sample.truth.fields['total_amount']:.2f}"
    assert total.replace(".", "") in allowed
    # The bill prints the amount, and it is still there for an LLM to read.
    assert total.split(".")[0] in result.clean_text.text.replace(",", "")


def test_a_number_nobody_explained_is_hidden_from_the_clean_text(services):
    sample = redraw("bill_bescom", 1, add="Internal ref 98765432109876")
    result = run(services, sample)
    assert "98765432109876" not in result.clean_text.text
    assert next(s for s in result.trace if s["step"] == "clean")["hidden"]["NUMBER"] >= 1


def test_the_trace_counts_what_was_hidden_by_kind_and_never_shows_it(services):
    sample = make("bill_bescom", 1)
    result = run(services, sample)
    step = next(s for s in result.trace if s["step"] == "clean")
    assert step["hidden"]["PERSON"] >= 1 and step["hidden"]["ADDRESS"] >= 1
    assert all(isinstance(n, int) for n in step["hidden"].values())
    assert_no_pii(json.dumps(result.to_json()), sample.truth)


def test_a_bill_holding_a_pan_is_restricted(services):
    plain = run(services, make("bill_bescom", 1))
    with_pan = run(services, redraw("bill_bescom", 1, add="PAN of the account holder: ABCDE1234F"))
    assert plain.sensitivity == Sensitivity.CONFIDENTIAL
    assert with_pan.sensitivity == Sensitivity.RESTRICTED
    assert "ABCDE1234F" not in with_pan.clean_text.text


def test_what_the_text_hides_is_in_the_vault_too(services):
    sample = redraw("bill_bescom", 1, add="PAN of the account holder: ABCDE1234F")
    document_id = submit(services, sample)
    result = Pipeline(services).process(document_id)
    token = next(t for t in result.clean_text.tokens if t.startswith("<PAN_"))
    assert services.vault.load(document_id)[token] == "ABCDE1234F"


# ---- When a detector is missing ----


def without_models(services):
    """The service as it runs when a model could not be loaded: the finder wants one it lacks."""
    from padpp.privacy.finder import PiiFinder

    finder = PiiFinder(services.finder.detectors, required=["gliner"])
    assert not finder.ready
    services.get_finder = lambda: finder
    return services


@pytest.fixture
def blind(services):
    return without_models(services)


def test_without_the_models_no_clean_text_is_made_and_the_result_says_so(blind):
    sample = make("bill_bescom", 1)
    result = run(blind, sample)
    assert result.clean_text is None
    assert [w.code for w in result.warnings] == ["pii_detection_unavailable"]
    step = next(s for s in result.trace if s["step"] == "clean")
    assert step["pii_detection"] == "unavailable"


def test_without_the_models_the_rules_output_is_still_hidden(blind):
    sample = make("bill_bescom", 1)
    result = run(blind, sample)
    assert result.fields["consumer_name"].value == "<PERSON_1>"
    assert_no_pii(json.dumps(result.to_json()), sample.truth)


def test_without_the_models_the_level_still_follows_what_could_be_found(blind):
    sample = redraw("bill_bescom", 1, add="PAN of the account holder: ABCDE1234F")
    assert run(blind, sample).sensitivity == Sensitivity.RESTRICTED


def test_an_unknown_document_has_no_clean_text(services):
    from synthetic.common import Truth
    from synthetic.generate import Sample
    from tests.helpers import pdf_of

    letter = Sample(
        "l.pdf", pdf_of("Minutes of the annual sports day"), Truth("UNKNOWN", {}, [], [])
    )
    assert run(services, letter).clean_text is None


# ---- An Aadhaar joined to other characters still lifts the level and stays out of the vault ----

JOINED = [
    "Mobile/Aadhaar: +91-90000-00012/3841-2753-5946",
    "Email murugan.selvaraj@example.com/384127535946 on file",
]


@pytest.mark.parametrize("line", JOINED, ids=["phone-and-aadhaar", "email-and-aadhaar"])
def test_an_aadhaar_joined_to_another_id_makes_the_bill_restricted(services, line):
    result = run(services, redraw("bill_bescom", 1, add=line))
    assert result.sensitivity == Sensitivity.RESTRICTED
    for digits in ("38412753 5946".replace(" ", ""), "3841-2753-5946"):
        assert digits not in result.clean_text.text


@pytest.mark.parametrize("line", JOINED, ids=["phone-and-aadhaar", "email-and-aadhaar"])
def test_an_aadhaar_joined_to_another_id_is_not_in_the_vault_in_full(services, line):
    document_id = submit(services, redraw("bill_bescom", 1, add=line))
    Pipeline(services).process(document_id)
    kept = " ".join(services.vault.load(document_id).values())
    squashed = "".join(c for c in kept if c.isdigit())
    assert "384127535946" not in squashed


# ---- A detector that fails ----


def test_a_detector_failing_fails_the_whole_document_and_keeps_nothing(services):
    """Safe, and what we want: a text only partly searched is not clean. The rules' output is
    lost with it, and the user is told the step and the error's type, never what it quoted."""
    from padpp.privacy.detectors.base import Rank
    from padpp.privacy.detectors.id_shapes import IdShapes
    from padpp.privacy.finder import PiiFinder

    class Boom:
        name, rank = "boom", Rank.NAME

        def find(self, text, language):
            raise ValueError("the text was Murugan Selvaraj 9000000012")

    services.get_finder = lambda: PiiFinder([IdShapes(), Boom()], required=["id_shapes", "boom"])
    document_id = submit(services, make("bill_bescom", 1))
    with pytest.raises(StepFailed) as failed:
        Pipeline(services).process(document_id)
    assert (failed.value.step, failed.value.error) == ("clean", "DetectorFailed")
    assert "Murugan" not in str(failed.value) and failed.value.__cause__ is None
    assert services.vault.load(document_id) == {}


# ---- Deeds ----


def test_a_deed_is_read_and_restricted(services):
    sample = make("deed_simple", 1)
    result = Pipeline(services).process(submit(services, sample))
    assert result.document_type == DocType.SALE_DEED
    assert result.sensitivity == Sensitivity.RESTRICTED
    assert result.fields["document_number"].value == sample.truth.fields["document_number"]
    assert result.fields["sellers.0.name"].value.startswith("<PERSON_")
    assert result.fields["sellers.0.aadhaar"].value.startswith("XXXX-XXXX-")
    assert result.fields["sellers.0.age"].value == 50
    assert_no_pii(json.dumps(result.to_json()), sample.truth)


def test_a_boundary_keeps_its_words_and_hides_the_names_and_numbers_inside(services):
    import re

    sample = make("deed_simple", 1)
    document_id = submit(services, sample)
    result = Pipeline(services).process(document_id)
    north, south = result.fields["boundaries.north"], result.fields["boundaries.south"]
    assert re.fullmatch(
        r"Plot No\. <PLOT_NO_\d+> belonging to Thiru\. <PERSON_\d+>", north.value
    ), north
    assert south.value == "20 feet wide road" and south.token is None
    assert not north.needs_review
    real = rehydrate(result, services.vault.load(document_id))
    for side in ("north", "south", "east", "west"):
        assert real.fields[f"boundaries.{side}"].value == sample.truth.fields[f"boundaries.{side}"]


def test_a_boundary_is_blank_and_marked_for_review_when_a_detector_was_missing(
    services, fake_finder
):
    """Without the name model a neighbour with no title word before the name would be missed, so
    at CONFIDENTIAL and above the whole text of a boundary is withheld, as a table's text is."""
    fake_finder.ready = False
    sample = redraw("deed_simple", 1, {"Vacant land left for a park": "land of Murugesan"})
    result = Pipeline(services).process(submit(services, sample))
    assert result.sensitivity == Sensitivity.RESTRICTED
    for side in ("north", "south", "east", "west"):
        field = result.fields[f"boundaries.{side}"]
        assert field.value is None and field.needs_review
    assert "Murugesan" not in json.dumps(result.to_json())
    assert [w.code for w in result.warnings] == ["pii_detection_unavailable"]
    assert result.clean_text is None


def test_a_notices_text_is_still_shown_when_a_detector_was_missing(services, fake_finder):
    """A notice is PUBLIC (nothing was found in it), so its words stay, for a person to check."""
    fake_finder.ready = False
    sample = make("notice_circular", 1)
    result = Pipeline(services).process(submit(services, sample))
    assert result.sensitivity == Sensitivity.PUBLIC
    assert result.fields["title"].value == sample.truth.fields["title"]
    assert result.fields["title"].needs_review


def test_hidden_instructions_in_a_deed_are_flagged_and_the_rules_still_read_it(services):
    trap = make("deed_injection", 1)
    result = Pipeline(services).process(submit(services, trap))
    assert [w.code for w in result.warnings].count("possible_injection") == 1
    assert result.fields["document_number"].value == trap.truth.fields["document_number"]


def test_an_ordinary_deed_and_bill_have_no_such_warning(services):
    for sample in (make("deed_simple", 1), make("bill_bescom", 1)):
        result = Pipeline(services).process(submit(services, sample))
        assert "possible_injection" not in [w.code for w in result.warnings]


def test_a_flagged_deed_asks_no_llm_even_for_its_gaps(services, monkeypatch):
    """Only the sections that can hold a gap go to the gateway, and the trap may sit outside
    them. So the warning itself must stop the call."""
    from padpp.doctypes import HANDLERS
    from padpp.models import DocType, Field, Source

    handler = type(HANDLERS[DocType.SALE_DEED])
    rules = handler.extract

    def forgetful(this, doc):
        found = rules(this, doc)
        found["document_number"] = Field(None, 0.0, Source.deterministic)
        return found

    monkeypatch.setattr(handler, "extract", forgetful)
    result = Pipeline(services).process(submit(services, make("deed_injection", 1)))
    [step] = [s for s in result.trace if s["step"] == "llm"]
    assert step["used"] is False and step["skipped"] == "possible_injection"
