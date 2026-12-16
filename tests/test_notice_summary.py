"""A public notice's summary: asked of an LLM through the gateway, or made from its first paragraph.

The detectors here are the two that need no model, plus a fake that knows one officer's name
(what the real name model is for), so no test loads the real models.
"""

import json
import re

import pytest

from padpp.models import DocType, Finding, Kind, Sensitivity, Source
from padpp.pipeline import Pipeline
from padpp.privacy.detectors.base import Rank
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.finder import PiiFinder
from synthetic.generate import make
from tests.gateway.conftest import Spy
from tests.helpers import assert_no_pii, redraw

OFFICER = "Basavaraj Hiremath"
WITH_OFFICER = {
    "come into effect at once.": f"come into effect at once. Queries go to Sri. {OFFICER}, Under Secretary."
}


class OfficerNames:
    """Stands for the name model: it knows one name, wherever it is printed."""

    name, rank = "officer-names", Rank.NAME

    def find(self, text, language):
        # A name can be split by a line break in the printed text.
        return [
            Finding(Kind.PERSON, m.start(), m.end(), Source.local_model, 0.9)
            for m in re.finditer(r"\s+".join(OFFICER.split()), text)
        ]


class BareCodes:
    """Stands for a model that tags a reference as a code when it sees it on its own, as a
    field's text is searched, though it said nothing of it inside the whole notice."""

    name, rank = "bare-codes", Rank.NAME

    def find(self, text, language):
        shown = text.strip()
        if re.fullmatch(r"[\w.\-]+(?:/[\w.\-]+)+", shown):
            return [Finding(Kind.CODE, 0, len(text), Source.local_model, 0.8)]
        return []


class CitationHalves:
    """Stands for the name model tagging the number and the year of "Central Act 16 of 1908" apart,
    as it does when a line breaks before the number."""

    name, rank = "citation-halves", Rank.NAME

    def find(self, text, language):
        return [
            Finding(Kind.NUMBER, m.start(1), m.end(1), Source.local_model, 0.8)
            for m in re.finditer(r"Act\s+(\d+)\s+of\s+(?=\d{4})", text)
        ] + [
            Finding(Kind.NUMBER, m.start(1), m.end(1), Source.local_model, 0.8)
            for m in re.finditer(r"Act\s+\d+\s+of\s+(\d{4})", text)
        ]


@pytest.fixture
def spies():
    return {"local": Spy("local"), "external": Spy("external")}


@pytest.fixture
def notice_services(env, clock, spies):
    from padpp.services import build_services
    from padpp.settings import Settings

    detectors = [IdShapes(), ContextDetector(), OfficerNames(), BareCodes(), CitationHalves()]
    finder = PiiFinder(detectors, required=[d.name for d in detectors])
    built = build_services(
        Settings.from_env(env), providers=spies, clock=clock, sleep=lambda s: None, finder=finder
    )
    built.test_finder = finder
    return built


@pytest.fixture
def process(notice_services):
    from padpp.api.uploads import accept

    def run(sample):
        return Pipeline(notice_services).process(
            accept(notice_services, sample.data, "n.pdf").document_id
        )

    return run


@pytest.fixture
def forget(monkeypatch):
    """Make the notice rules find nothing, as the acceptance tests do to make an LLM work harder."""
    from padpp.doctypes.public_notice import PublicNotice
    from padpp.models import Field

    def nothing():
        monkeypatch.setattr(
            PublicNotice,
            "extract",
            lambda self, doc: {s.name: Field(None, 0.0, Source.deterministic) for s in self.fields},
        )

    return nothing


def llm_step(result):
    [step] = [step for step in result.trace if step["step"] == "llm"]
    return step


def reply(summary):
    return {"summary": summary}


def test_a_notice_with_nothing_personal_goes_out_as_written_and_is_logged(process, spies):
    sample = make("notice_circular", 1)
    result = process(sample)
    assert result.document_type == DocType.PUBLIC_NOTICE
    assert result.sensitivity == Sensitivity.PUBLIC
    [prompt] = spies["external"].prompts
    assert spies["local"].prompts == []
    for words in (sample.truth.fields["title"], sample.truth.fields["reference_number"]):
        assert words in prompt
    assert "In exercise of the powers" in prompt
    step = llm_step(result)
    assert step["used"] is True and step["policy"] == "public_raw_text"
    assert step["model"] == "external-spy" and step["outcome"] == "not_found"


def test_the_llm_step_comes_after_clean(process):
    steps = [step["step"] for step in process(make("notice_circular", 1)).trace]
    assert steps == ["read", "classify", "rules", "check", "clean", "llm"]


def test_a_named_officer_is_hidden_before_the_notice_goes_out(process, spies):
    sample = redraw("notice_circular", 1, WITH_OFFICER)
    result = process(sample)
    assert result.sensitivity == Sensitivity.INTERNAL
    [prompt] = spies["external"].prompts
    assert OFFICER.split()[1] not in prompt and "Queries go to" in prompt
    assert llm_step(result)["policy"] == "internal_cleaned_text"


def test_the_fallback_summary_does_not_show_a_name_in_the_first_paragraph(process, spies):
    sample = redraw(
        "notice_circular",
        1,
        {"Karnataka hereby": f"Karnataka, through {OFFICER}, hereby"},
    )
    result = process(sample)
    summary = result.fields["summary"]
    assert summary.source == "deterministic" and summary.value.startswith("In exercise")
    assert "Hiremath" not in json.dumps(result.to_json())
    assert "<PERSON_1>" in summary.value


def test_the_summary_falls_back_to_the_first_paragraph(process):
    summary = process(make("notice_circular", 1)).fields["summary"]
    assert summary.source == "deterministic"
    assert summary.value.startswith("In exercise of the powers")
    assert len(summary.value.split()) <= 60


def test_a_summary_from_the_llm_is_kept_and_marked(process, spies):
    written = "Every registration office must keep a clean waiting room and drinking water."
    spies["external"].replies = [reply(written)]
    summary = process(make("notice_circular", 1)).fields["summary"]
    assert summary.value == written and summary.source == "llm"
    assert summary.confidence <= 0.7 and summary.needs_review


def test_a_long_summary_from_the_llm_is_cut_to_sixty_words(process, spies):
    spies["external"].replies = [reply(" ".join(["Offices shall act."] * 30))]
    summary = process(make("notice_circular", 1)).fields["summary"]
    assert len(summary.value.split()) == 60 and summary.source == "llm"


def test_a_summary_with_an_id_in_it_is_dropped_and_the_paragraph_is_used(process, spies):
    spies["external"].replies = [reply("Call 98450 12345 for details.")]
    result = process(make("notice_circular", 1))
    assert result.fields["summary"].source == "deterministic"
    assert llm_step(result)["outcome"] == "not_found"


def test_an_llm_that_is_down_leaves_the_first_paragraph(process, spies):
    spies["external"].error = ConnectionError("down")
    result = process(make("notice_circular", 1))
    assert result.fields["summary"].source == "deterministic"
    assert llm_step(result)["outcome"] == "unavailable" and llm_step(result)["used"] is True


def test_a_finder_that_is_not_ready_means_no_llm_call(process, spies, notice_services):
    notice_services.test_finder.ready = False
    result = process(make("notice_circular", 1))
    assert spies["external"].prompts == [] and spies["local"].prompts == []
    assert llm_step(result)["used"] is False
    assert result.fields["summary"].value is None  # nothing was vetted, so nothing is shown


def test_a_stray_code_keeps_the_notice_from_going_out_raw(process, spies):
    sample = redraw("notice_circular", 1, add="Case file ZX98765432.")
    result = process(sample)
    assert result.sensitivity == Sensitivity.PUBLIC  # a code is not personal
    [prompt] = spies["external"].prompts
    assert "ZX98765432" not in prompt
    assert llm_step(result)["policy"] == "public_cleaned_text"


def test_the_notice_goes_out_raw_even_when_the_rules_read_nothing(process, spies, forget):
    forget()
    sample = make("notice_circular", 1)
    result = process(sample)
    [prompt] = spies["external"].prompts
    assert sample.truth.fields["reference_number"] in prompt
    assert llm_step(result)["policy"] == "public_raw_text"


def test_the_named_officer_is_hidden_even_when_the_rules_read_nothing(process, spies, forget):
    forget()
    result = process(redraw("notice_circular", 1, WITH_OFFICER))
    [prompt] = spies["external"].prompts
    assert "Hiremath" not in prompt
    assert llm_step(result)["policy"] == "internal_cleaned_text"


def test_the_notices_own_references_are_not_hidden(process, spies):
    sample = make("notice_circular", 2)
    process(sample)
    [prompt] = spies["external"].prompts
    for reference in sample.truth.lookalikes:
        assert reference in prompt


def test_no_personal_value_reaches_an_llm_from_a_notice(process, spies):
    sample = redraw("notice_circular", 3, WITH_OFFICER)
    sample.truth.pii.append(("PERSON", OFFICER))
    process(sample)
    assert spies["external"].prompts
    for prompt in spies["external"].prompts:
        assert_no_pii(prompt, sample.truth)


def test_a_named_officer_in_the_title_or_the_authority_is_hidden_in_the_result(process):
    """The fields of a notice are free text: what the finder finds inside them is a token, but
    the rest of their wording stays."""
    printed = make("notice_circular", 1).truth.fields["title"]
    sample = redraw(
        "notice_circular",
        1,
        {
            printed: f"Transfer of Sri. {OFFICER}, Deputy Registrar",
            "GOVERNMENT OF KARNATAKA": f"GOVERNMENT OF KARNATAKA, {OFFICER}",
        },
    )
    result = process(sample)
    assert result.sensitivity == Sensitivity.INTERNAL
    title, authority = result.fields["title"].value, result.fields["issuing_authority"].value
    assert "Hiremath" not in json.dumps(result.to_json())
    assert title.startswith("Transfer of ") and "<PERSON_" in title and "Deputy Registrar" in title
    assert authority.startswith("GOVERNMENT OF KARNATAKA") and "<PERSON_" in authority


def test_a_notice_with_no_finding_shows_its_title_and_authority_as_printed(process):
    sample = make("notice_circular", 1)
    result = process(sample)
    assert result.fields["title"].value == sample.truth.fields["title"]
    assert result.fields["issuing_authority"].value == sample.truth.fields["issuing_authority"]


def test_a_reference_a_detector_tags_alone_does_not_stop_an_officers_notice_going_out(
    process, spies
):
    result = process(redraw("notice_circular", 1, WITH_OFFICER))
    assert (
        result.fields["reference_number"].value
        == make("notice_circular", 1).truth.fields["reference_number"]
    )
    [prompt] = spies["external"].prompts
    assert llm_step(result)["outcome"] != "blocked_scan"
    assert "Hiremath" not in prompt and "Queries go to" in prompt


@pytest.mark.parametrize("seed", [2, 3, 4, 5])
def test_a_law_cited_by_number_and_year_does_not_keep_a_notice_from_going_out_raw(
    process, spies, seed
):
    sample = make("notice_circular", seed)
    result = process(sample)
    [prompt] = spies["external"].prompts
    assert "Central Act 16 of 1908" in " ".join(prompt.split())
    assert llm_step(result)["policy"] == "public_raw_text"
    assert llm_step(result)["outcome"] != "blocked_scan"
