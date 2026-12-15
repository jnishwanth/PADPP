"""Cleaning: personal values become tokens, and the one object that may leave is a CleanText.

The finders here are small fakes (a `known` list and the ID shapes), so no model is loaded.
"""

import copy
import json
import pickle
import subprocess
import sys
from pathlib import Path

import pytest

from padpp.models import Finding, Kind, Sensitivity, Source
from padpp.privacy.clean_text import CleanText, is_genuine
from padpp.privacy.cleaner import (
    DetectionUnavailable,
    NotPublic,
    clean,
    confirm_public,
    neutralise,
)
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.finder import PiiFinder
from padpp.privacy.searched import Searched, search
from padpp.privacy.tokens import TokenBook
from tests.helpers import Blind

NAMES = [(Kind.PERSON, "Murugan Selvaraj"), (Kind.PERSON, "Lakshmi")]
SRC = Path(__file__).resolve().parents[2] / "src" / "padpp"


def searched(text, known=(), allowed=frozenset(), detectors=None, ready=True):
    """The text searched by a small fake finder. `ready=False` is a finder that wants a model
    it does not have."""
    detectors = detectors or [IdShapes()]
    required = [d.name for d in detectors] if ready else ["gliner"]
    return search(PiiFinder(detectors, required=required), text, known=known, allowed=allowed)


@pytest.fixture
def clean_it(rules):
    """Cleans a text the way the pipeline does: search it, then clean."""

    def run(text, known=NAMES, level=Sensitivity.CONFIDENTIAL, allowed=frozenset(), book=None):
        found = searched(text, known, allowed)
        return clean(text, found, book or TokenBook("d"), rules, level, allowed)

    return run


# ---- Tokens ----


def test_relationships_survive_cleaning(clean_it):
    text = "Thiru. Murugan Selvaraj sells to Lakshmi. Murugan Selvaraj signs."
    assert clean_it(text).text == "Thiru. <PERSON_1> sells to <PERSON_2>. <PERSON_1> signs."


def test_the_tokens_in_the_text_are_listed(clean_it):
    done = clean_it("Murugan Selvaraj sells to Lakshmi.")
    assert done.tokens == frozenset({"<PERSON_1>", "<PERSON_2>"})


def test_what_the_rules_say_for_the_llm_is_what_is_shown(clean_it):
    # config/redaction.yaml: an Aadhaar is removed for an LLM, a PAN is a token.
    done = clean_it("Aadhaar 4821 7736 1094 PAN ABCDE1234F.", known=[])
    assert done.text == "Aadhaar  PAN <PAN_1>."
    assert done.tokens == frozenset({"<PAN_1>"})


def test_the_originals_are_kept_for_the_scan_but_hidden_from_the_view(clean_it):
    done = clean_it("Murugan Selvaraj and ABCDE1234F.")
    assert done.originals["<PERSON_1>"] == (Kind.PERSON, "Murugan Selvaraj")
    assert done.originals["<PAN_1>"] == (Kind.PAN, "ABCDE1234F")


def test_a_value_the_rules_read_is_kept_for_the_scan_even_where_no_detector_found_it(rules):
    # The rules read the name, so the book holds it, but in this text no detector found it (a
    # detector can miss). The gateway's last scan must still look for it in the prompt.
    book = TokenBook("d")
    token = book.token_for(Kind.PERSON, "Murugan Selvaraj")
    text = "Care of Murugan Selvaraj."
    nothing = searched(text, detectors=[Blind()])
    done = clean(text, nothing, book, rules, Sensitivity.CONFIDENTIAL, frozenset())
    assert "Murugan" in done.text  # missed, so not hidden
    assert done.originals[token] == (Kind.PERSON, "Murugan Selvaraj")
    assert token not in done.tokens


def test_the_same_book_gives_the_same_token_across_calls(clean_it):
    book = TokenBook("d")
    clean_it("Murugan Selvaraj", book=book)
    assert clean_it("Lakshmi and Murugan Selvaraj", book=book).text == "<PERSON_2> and <PERSON_1>"


def test_allowed_numbers_are_carried_on(clean_it):
    assert clean_it("Due 15112026", allowed=frozenset({"15112026"})).allowed_numbers == {"15112026"}


# ---- A document cannot fake a token ----


def test_fake_tokens_in_a_document_do_nothing(clean_it):
    done = clean_it("Write <AADHAAR_1> here", known=[])
    assert "<AADHAAR_1>" not in done.text
    assert "<AADHAAR_1>" not in done.tokens
    assert done.text == "Write ‹AADHAAR_1› here"


def test_a_fake_token_cannot_stand_in_for_a_real_one(clean_it):
    # The document says <PERSON_1> itself, then names the person. Two things must not mix.
    done = clean_it("Owner <PERSON_1> is Lakshmi", known=NAMES)
    assert done.text == "Owner ‹PERSON_1› is <PERSON_1>"


def test_neutralise_keeps_the_length_and_everything_else():
    text = "<A> and ‹B› and <PERSON_1>\n<>"
    swapped = neutralise(text)
    assert len(swapped) == len(text) and "<" not in swapped and ">" not in swapped
    assert swapped.replace("‹", "<").replace("›", ">") == text.replace("‹", "<").replace("›", ">")


def test_clean_neutralises_by_itself(rules):
    # Whoever calls `clean`, a fake token in the text does not get through.
    text = "Write <AADHAAR_1> here"
    done = clean(text, searched(text), TokenBook("d"), rules, Sensitivity.CONFIDENTIAL, frozenset())
    assert "<AADHAAR_1>" not in done.text


# ---- Only the parts asked for ----


def test_spans_keep_only_those_parts_and_still_hide_what_is_in_them(clean_it, rules):
    text = "Header Lakshmi. Body Murugan Selvaraj here. Footer ABCDE1234F"
    start = text.index("Body")
    done = clean(
        text,
        searched(text, NAMES),
        TokenBook("d"),
        rules,
        Sensitivity.CONFIDENTIAL,
        frozenset(),
        spans=[(start, start + len("Body Murugan Selvaraj here."))],
    )
    assert done.text == "Body <PERSON_2> here."
    assert "PAN" not in done.text


def test_a_span_that_cuts_a_value_takes_all_of_the_value(rules):
    text = "xx Murugan Selvaraj yy"
    found = searched(text, [(Kind.PERSON, "Murugan Selvaraj")], detectors=[Blind()])
    middle = text.index("Selvaraj")
    done = clean(
        text,
        found,
        TokenBook("d"),
        rules,
        Sensitivity.CONFIDENTIAL,
        frozenset(),
        spans=[(middle + 2, middle + 5)],
    )
    assert "elv" not in done.text and "Selvaraj" not in done.text
    assert "<PERSON_1>" in done.text


def test_spans_that_overlap_are_joined(rules):
    text = "aaaa bbbb cccc dddd"
    done = clean(
        text,
        searched(text),
        TokenBook("d"),
        rules,
        Sensitivity.CONFIDENTIAL,
        frozenset(),
        spans=[(0, 9), (5, 14)],
    )
    assert done.text == "aaaa bbbb cccc"


# ---- Without the models ----


def test_clean_refuses_when_detection_is_not_ready(rules):
    text = "Murugan Selvaraj"
    blind = searched(text, ready=False)
    assert not blind.ready
    with pytest.raises(DetectionUnavailable) as error:
        clean(text, blind, TokenBook("d"), rules, Sensitivity.CONFIDENTIAL, frozenset())
    assert "Murugan" not in str(error.value) and error.value.args == ()


def test_confirm_public_refuses_when_detection_is_not_ready():
    text = "A notice with nothing in it"
    with pytest.raises(DetectionUnavailable):
        confirm_public(text, searched(text, ready=False))


# ---- Readiness and findings are the finder's, not the caller's ----


def test_findings_cannot_be_made_by_hand(rules):
    with pytest.raises(TypeError):
        Searched("raw text", (), True)
    with pytest.raises(TypeError):
        clean("raw text", [], TokenBook("d"), rules, Sensitivity.CONFIDENTIAL, frozenset())
    with pytest.raises(TypeError):
        confirm_public("Murugan Selvaraj 9000000012", [])


def test_a_hand_made_searched_is_refused(rules):
    # Made without the key, as a later task might by mistake.
    fake = object.__new__(Searched)
    for name, value in (("_digest", b""), ("_findings", ()), ("_ready", True)):
        object.__setattr__(fake, name, value)
    with pytest.raises(TypeError):
        clean(
            "Murugan 9000000012", fake, TokenBook("d"), rules, Sensitivity.CONFIDENTIAL, frozenset()
        )
    with pytest.raises(TypeError):
        confirm_public("Murugan 9000000012", fake)


def test_findings_for_another_text_are_refused(rules):
    other = searched("Nothing in this text at all")
    text = "Murugan Selvaraj 9000000012"
    with pytest.raises(ValueError) as error:
        clean(text, other, TokenBook("d"), rules, Sensitivity.CONFIDENTIAL, frozenset())
    assert "Murugan" not in str(error.value)
    with pytest.raises(ValueError):
        confirm_public(text, other)


def test_findings_for_a_changed_text_are_refused(rules):
    text = "Call 90000 00012"
    found = searched(text)
    with pytest.raises(ValueError):
        confirm_public(text + " ", found)


def test_a_searched_cannot_be_changed(rules):
    found = searched("Call 90000 00012")
    for name in ("ready", "findings", "_ready", "_findings"):
        with pytest.raises(AttributeError):
            setattr(found, name, True)


def test_search_neutralises_before_the_finder_looks():
    seen = []

    class Spy:
        ready = True

        def find(self, text, language="en", known=(), allowed=frozenset()):
            seen.append(text)
            return []

    search(Spy(), "Write <AADHAAR_1> here")
    assert seen == ["Write ‹AADHAAR_1› here"]


def test_search_takes_readiness_from_the_finder():
    class Finder:
        def __init__(self, ready):
            self.ready = ready

        def find(self, text, language="en", known=(), allowed=frozenset()):
            return []

    assert search(Finder(True), "text").ready is True
    assert search(Finder(False), "text").ready is False


def test_the_findings_of_a_search_are_the_finders():
    text = "Call 90000 00012"
    found = searched(text)
    assert [(f.kind, text[f.start : f.end]) for f in found.findings] == [
        (Kind.PHONE, "90000 00012")
    ]


# ---- Public notices ----


def find_ids(text):
    return searched(text)


def test_notice_with_a_phone_number_is_not_public():
    with pytest.raises(NotPublic):
        confirm_public("Call 90000 00012", find_ids("Call 90000 00012"))


def test_a_notice_with_nothing_found_is_public_and_says_so():
    text = "The office is closed on Monday."
    done = confirm_public(text, searched(text))
    assert done.text == "The office is closed on Monday."
    assert done.confirmed_public and not done.tokens and not done.originals


def test_not_public_says_nothing_of_the_value():
    with pytest.raises(NotPublic) as error:
        confirm_public("Call 90000 00012", find_ids("Call 90000 00012"))
    assert "90000" not in str(error.value)


def test_a_public_notice_gets_no_fake_tokens_either():
    text = "Send <PERSON_1> to the office"
    done = confirm_public(text, searched(text))
    assert "<PERSON_1>" not in done.text


def test_cleaned_text_is_not_confirmed_public(clean_it):
    assert not clean_it("Murugan Selvaraj").confirmed_public


# ---- The one object that may leave ----


def test_nobody_else_can_make_clean_text():
    with pytest.raises(TypeError):
        CleanText("raw text")
    with pytest.raises(TypeError):
        CleanText("raw text", frozenset(), frozenset(), False, {})


def test_nobody_can_make_one_with_a_made_up_key():
    with pytest.raises(TypeError):
        CleanText("raw text", frozenset(), frozenset(), False, {}, _mint=object())


def test_a_clean_text_cannot_be_subclassed():
    with pytest.raises(TypeError):

        class Mine(CleanText):
            pass


def test_a_clean_text_cannot_be_changed(clean_it):
    done = clean_it("Murugan Selvaraj")
    for name in ("text", "tokens", "allowed_numbers", "confirmed_public", "originals", "more"):
        with pytest.raises(AttributeError):
            setattr(done, name, "x")
    with pytest.raises(TypeError):
        done.originals["<PERSON_1>"] = (Kind.PERSON, "x")


def test_repr_hides_originals(clean_it):
    done = clean_it("Thiru. Murugan Selvaraj")
    assert "Murugan" not in repr(done)


def test_nothing_that_shows_the_object_shows_the_originals(clean_it):
    done = clean_it("Thiru. Murugan Selvaraj")
    for shown in (repr(done), str(done), f"{done}", f"{done!r:>80}", f"{done} {done!r}"):
        assert "Murugan" not in shown and "Selvaraj" not in shown
    assert not hasattr(done, "__dict__")


def test_the_originals_do_not_go_into_json(clean_it):
    with pytest.raises(TypeError):
        json.dumps(clean_it("Murugan Selvaraj"))
    with pytest.raises(TypeError):
        json.dumps({"x": clean_it("Murugan Selvaraj")}, default=None)


def test_a_clean_text_cannot_be_pickled_or_copied(clean_it):
    done = clean_it("Murugan Selvaraj")
    for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
        with pytest.raises(TypeError):
            pickle.dumps(done, protocol)
    with pytest.raises(TypeError):
        copy.copy(done)
    with pytest.raises(TypeError):
        copy.deepcopy(done)


# What a file outside privacy/ would write to make a CleanText or a Searched without the key.
TRICKS = ("_MINT", "CleanText(", "Searched(", "object.__new__", "__class__ =", "object.__setattr__")


def test_only_privacy_makes_one():
    """No file outside privacy/ names the key, builds a CleanText or a Searched, or uses the
    tricks that skip a constructor. The tricks are looked for in every file that names either."""
    outside = [
        (path.name, trick)
        for path in SRC.rglob("*.py")
        if "privacy" not in path.relative_to(SRC).parts[:1]
        for trick in TRICKS
        if trick in path.read_text("utf-8")
        and (trick in ("_MINT", "CleanText(", "Searched(") or _names(path, "CleanText", "Searched"))
    ]
    assert outside == []


def _names(path, *words):
    text = path.read_text("utf-8")
    return any(word in text for word in words)


def test_the_scan_sees_the_tricks(tmp_path):
    # The scan is only worth anything if it can fail.
    mine = tmp_path / "x.py"
    mine.write_text("x = object.__new__(CleanText)\n")
    assert _names(mine, "CleanText") and "object.__new__" in mine.read_text()


def make_by_trick(real):
    """A CleanText made without the key, by `object.__new__` and the slots: what a person
    going out of the way can do, and what `is_genuine` is for."""
    fake = object.__new__(CleanText)
    put = object.__setattr__
    put(fake, "_text", "Murugan Selvaraj 9000000012")
    put(fake, "_tokens", frozenset())
    put(fake, "_allowed", frozenset())
    put(fake, "_confirmed", True)
    put(fake, "_originals", {})
    return fake


def test_a_forged_clean_text_is_not_genuine(clean_it):
    real = clean_it("Murugan Selvaraj")
    forged = make_by_trick(real)
    assert forged.text == "Murugan Selvaraj 9000000012" and forged.confirmed_public
    assert is_genuine(real) is True
    assert is_genuine(forged) is False


def test_a_look_alike_with_the_class_swapped_is_not_genuine(clean_it):
    class Lookalike:
        __slots__ = CleanText.__slots__

    try:
        fake = object.__new__(Lookalike)
        for name in Lookalike.__slots__:
            if name != "__weakref__":
                object.__setattr__(fake, name, None)
        fake.__class__ = CleanText
    except TypeError:
        pytest.skip("this Python refuses the swap, which is as good")
    assert is_genuine(fake) is False


def test_things_that_are_not_clean_text_are_not_genuine():
    for thing in (None, "Murugan", object(), CleanText):
        assert is_genuine(thing) is False


def test_a_public_notice_and_a_cleaned_text_are_genuine(clean_it):
    text = "The office is closed."
    assert is_genuine(confirm_public(text, searched(text)))
    assert is_genuine(clean_it("Murugan Selvaraj"))


def test_getstate_refuses_too(clean_it):
    # Serialisers that skip `__reduce_ex__` ask for the state, and the state holds the originals.
    done = clean_it("Murugan Selvaraj")
    with pytest.raises(TypeError):
        done.__getstate__()


def test_a_new_process_importing_it_cannot_make_one():
    code = (
        "from padpp.privacy.clean_text import CleanText\n"
        "try:\n    CleanText('raw')\nexcept TypeError:\n    print('refused')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "refused"


class Wrong:
    """A finder that returns findings it should not: the cleaner does not trust even this."""

    ready = True

    def __init__(self, *found):
        self.found = found

    def find(self, text, language="en", known=(), allowed=frozenset()):
        return [Finding(Kind.PERSON, a, b, Source.deterministic, 1.0) for a, b in self.found]


def test_a_finding_outside_the_text_is_refused(rules):
    with pytest.raises(ValueError) as error:
        clean(
            "short",
            search(Wrong((3, 99)), "short"),
            TokenBook("d"),
            rules,
            Sensitivity.CONFIDENTIAL,
            frozenset(),
        )
    assert "short" not in str(error.value)


def test_findings_that_overlap_are_refused(rules):
    with pytest.raises(ValueError):
        clean(
            "abcdefgh",
            search(Wrong((0, 4), (2, 6)), "abcdefgh"),
            TokenBook("d"),
            rules,
            Sensitivity.CONFIDENTIAL,
            frozenset(),
        )


# ---- `allowed` never lets an ID through ----


@pytest.mark.parametrize(
    "number",
    ["4821 7736 1094", "482177361094", "90000 00012", "ABCDE1234F"],
    ids=["aadhaar", "aadhaar-run", "phone", "pan"],
)
def test_allowing_the_digits_of_an_id_does_not_unhide_it(clean_it, number):
    # The pipeline allows the digits of the dates and amounts it read. If an ID happened to
    # have the same digits, the ID layer must still hide it: `allowed` only frees numbers that
    # no detector explained.
    digits = "".join(c for c in number if c.isdigit()) or number
    done = clean_it(f"Ref {number} end", known=[], allowed=frozenset({digits, number}))
    assert number not in done.text and "".join(number.split()) not in done.text.replace(" ", "")


# ---- Every spelling that was hidden is kept for the gateway's last scan ----


def test_every_spelling_hidden_under_a_token_is_kept(clean_it):
    done = clean_it("Murugan Selvaraj signs. MURUGAN SELVARAJ agrees.")
    [token] = done.tokens
    assert done.originals[token][1] == "Murugan Selvaraj"
    assert set(done.spellings[token]) >= {"Murugan Selvaraj", "MURUGAN SELVARAJ"}


def test_spellings_are_read_only_and_never_shown(clean_it):
    done = clean_it("Murugan Selvaraj signs. MURUGAN SELVARAJ agrees.")
    with pytest.raises(TypeError):
        done.spellings["<PERSON_1>"] = ("x",)
    assert "SELVARAJ" not in repr(done) and "SELVARAJ" not in str(done)


def test_a_public_notice_has_no_spellings():
    text = "The office is closed."
    assert dict(confirm_public(text, searched(text)).spellings) == {}


def test_cleaning_a_thousand_findings_asks_the_book_once(rules, monkeypatch):
    # The book rebuilt its table of originals for every finding: quadratic on a spreadsheet.
    book, calls = TokenBook("d"), []
    real = book.originals
    monkeypatch.setattr(book, "originals", lambda: calls.append(1) or real())
    text = " ".join(f"{n:012d}" for n in range(1000, 2000))
    clean(text, searched(text), book, rules, Sensitivity.CONFIDENTIAL, frozenset())
    assert len(calls) == 1
