"""The rules for public notices: what they read, and the short summary made without an LLM."""

import pytest

from padpp.classify.classifier import classify
from padpp.doctypes import HANDLERS, handlers_for
from padpp.models import DocType, Sensitivity, Source
from synthetic.generate import make
from tests.doctypes.conftest import CONFIG

NOTICE = HANDLERS[DocType.PUBLIC_NOTICE]
SEEDS = range(1, 11)
READ = ("title", "issuing_authority", "date", "reference_number")


def got(fields):
    return {name: field.value for name, field in fields.items()}


@pytest.mark.parametrize("seed", SEEDS)
def test_reads_the_notice(seed, read):
    sample = make("notice_circular", seed)
    found = got(NOTICE.extract(read(sample)))
    assert {k: found[k] for k in READ} == {k: sample.truth.fields[k] for k in READ}


def test_a_notice_is_public_and_has_no_personal_field():
    assert NOTICE.base_sensitivity == Sensitivity.PUBLIC
    assert all(spec.kind is None for spec in NOTICE.fields)


def test_only_the_fields_that_can_hold_a_persons_words_are_free_text(read):
    """A detector may find a name in a title, an authority or a summary, so those are searched
    inside. A reference is a code and a date is a date: a guess at them would hide a public value."""
    fields = NOTICE.extract(read(make("notice_circular", 1)))
    assert {name: field.free_text for name, field in fields.items()} == {
        "title": True,
        "issuing_authority": True,
        "date": False,
        "reference_number": False,
        "summary": True,
    }


@pytest.mark.parametrize("seed", SEEDS)
def test_the_summary_is_the_first_paragraph_in_at_most_sixty_words(seed, read):
    summary = NOTICE.extract(read(make("notice_circular", seed)))["summary"]
    assert summary.source == Source.deterministic
    assert summary.value.startswith("In exercise of the powers")
    assert 0 < len(summary.value.split()) <= 60
    assert (
        summary.value.endswith("using the space and the funds it already has.")
        or len(summary.value.split()) == 60
    )  # all of the paragraph, up to 60 words
    assert "1)" not in summary.value  # the clauses are the next paragraph


def test_a_long_paragraph_is_cut_to_sixty_words(read_text):
    words = " ".join(f"word{n}" for n in range(200))
    summary = NOTICE.extract(read_text(f"Subject: A rule\n\n     {words}"))["summary"]
    assert summary.value == " ".join(f"word{n}" for n in range(60))


def test_cap_summary_cuts_to_sixty_words_and_keeps_short_ones():
    assert len(NOTICE.cap_summary(" ".join(["a"] * 90)).split()) == 60
    assert NOTICE.cap_summary("  Offices   shall act. ") == "Offices shall act."


def test_what_is_not_there_is_none(read_text):
    found = got(NOTICE.extract(read_text("Nothing to see here.")))
    assert found["title"] is None and found["reference_number"] is None and found["date"] is None


def test_a_notice_is_told_from_a_bill_and_a_bill_from_a_notice(read):
    handlers = handlers_for(CONFIG)
    for seed in SEEDS:
        assert (
            classify(read(make("notice_circular", seed)), handlers).doc_type
            == DocType.PUBLIC_NOTICE
        )
        assert classify(read(make("bill_bescom", seed)), handlers).doc_type == DocType.EB_BILL


@pytest.mark.parametrize("seed", SEEDS)
def test_every_reference_and_the_date_the_notice_prints_are_public(seed, read):
    sample = make("notice_circular", seed)
    printed = sample.truth.fields["date"].strftime("%d-%m-%Y")
    public = NOTICE.public_values(read(sample).text)
    assert public == {*sample.truth.lookalikes, printed, printed.replace("-", "")}


def test_only_a_labelled_code_with_a_slash_or_a_labelled_date_is_public(read_text):
    text = (
        "No: RD/12/ABCD/2026\nReference: Notification No. RD/1/XY/2024\nPAN No. ABCDE1234F\n"
        "No: 998877665544\nDated: 3 March 2026\nBorn on 01-01-1990\nDate: tomorrow"
    )
    assert NOTICE.public_values(read_text(text).text) == {
        "RD/12/ABCD/2026",
        "RD/1/XY/2024",
        "3 March 2026",
        "32026",
    }


def test_the_handler_reads_the_config_folder_it_is_given():
    assert handlers_for(CONFIG)[DocType.PUBLIC_NOTICE].fields == NOTICE.fields
