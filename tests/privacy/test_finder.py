"""The finder: every detector's findings come together, overlaps are settled, and nothing is
left that looks like an ID. The detectors here are small fakes, so no model is needed, except in
the tests that take the `finder` fixture."""

import itertools
import socket

import pytest

from padpp.models import Finding, Kind, Source
from padpp.privacy.detectors.base import Rank
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.finder import DetectorFailed, PiiFinder


class Fixed:
    """A detector that finds what it was told to, wherever it is asked."""

    def __init__(self, name, rank, *findings):
        self.name, self.rank, self.findings = name, rank, findings

    def find(self, text, language):
        return [
            Finding(kind, start, end, Source.deterministic, score)
            for kind, start, end, score in self.findings
        ]


def hidden(text, finder, **kw):
    return [text[f.start : f.end] for f in finder.find(text, **kw)]


def kinds(text, finder, **kw):
    return [(f.kind, text[f.start : f.end]) for f in finder.find(text, **kw)]


# ---- Overlaps ----


def test_findings_that_overlap_are_hidden_as_one_stretch():
    text = "0123456789 abcdefghij"
    a = Fixed("a", Rank.NAME, (Kind.PERSON, 0, 6, 0.9))
    b = Fixed("b", Rank.NAME, (Kind.PERSON, 4, 10, 0.8), (Kind.PERSON, 11, 14, 0.8))
    assert hidden(text, PiiFinder([a, b])) == ["0123456789", "abc"]


def test_findings_that_touch_are_one_stretch():
    text = "abcdefghij"
    finder = PiiFinder([Fixed("a", Rank.NAME, (Kind.PERSON, 0, 4, 0.9), (Kind.PERSON, 4, 8, 0.9))])
    assert hidden(text, finder) == ["abcdefgh"]


def test_the_kind_comes_from_the_most_specific_layer_in_order_id_known_context_name():
    text = "xxxxxxxxxxxx"
    layers = {
        Rank.NAME: Kind.PERSON,
        Rank.CONTEXT: Kind.ADDRESS,
        Rank.KNOWN: Kind.PLACE,
        Rank.ID: Kind.PHONE,
    }
    # The same stretch from each layer, with the lowest layer the surest of itself.
    detectors = [
        Fixed(rank.name, rank, (kind, 0, 12, 0.99 - rank / 10)) for rank, kind in layers.items()
    ]
    for dropped in (None, Rank.ID, Rank.KNOWN, Rank.CONTEXT):
        used = [d for d in detectors if d.rank != dropped and (dropped is None or d.rank > dropped)]
        expected = min(used, key=lambda d: d.rank).findings[0][0]
        assert kinds(text, PiiFinder(used)) == [(expected, text)]


def test_the_stretch_is_the_whole_of_both_whatever_the_kind():
    text = "0123456789012"
    ids = Fixed("ids", Rank.ID, (Kind.PHONE, 0, 5, 0.9))
    names = Fixed("names", Rank.NAME, (Kind.PERSON, 3, 13, 0.99))
    assert kinds(text, PiiFinder([ids, names])) == [(Kind.PHONE, text)]


def test_in_the_same_layer_the_longer_finding_gives_the_kind():
    text = "0123456789"
    one = Fixed("n", Rank.NAME, (Kind.PLACE, 0, 4, 0.99), (Kind.ADDRESS, 0, 10, 0.5))
    assert kinds(text, PiiFinder([one])) == [(Kind.ADDRESS, text)]


def test_a_pin_code_inside_an_address_leaves_the_stretch_an_address():
    text = "No. 5, Salem - 636455"
    pin = Fixed("ids", Rank.ID, (Kind.PINCODE, 15, 21, 0.9))
    address = Fixed("names", Rank.NAME, (Kind.ADDRESS, 0, 21, 0.8))
    assert kinds(text, PiiFinder([pin, address])) == [(Kind.ADDRESS, text)]
    assert kinds(text, PiiFinder([pin])) == [(Kind.PINCODE, "636455")]


def test_the_result_is_sorted_and_never_overlaps():
    text = "a" * 60
    finder = PiiFinder(
        [Fixed("x", Rank.NAME, *[(Kind.PERSON, s, s + 7, 0.9) for s in (40, 0, 5, 20, 24)])]
    )
    found = finder.find(text)
    assert [(f.start, f.end) for f in found] == [(0, 12), (20, 31), (40, 47)]
    assert all(a.end < b.start for a, b in itertools.pairwise(found))


# ---- The ID checks of Task 5, which overlap one another ----


@pytest.mark.parametrize(
    "text,value",
    [
        ("code abcde1234f here", "abcde1234f"),  # a PAN's shape in lower case, score 0.5
        ("4234\n5678\n9012", "4234\n5678\n9012"),  # three groups on three lines, 0.6
        ("call 919876543210 now", "919876543210"),  # a phone and an Aadhaar at once
        ("Aadhaar: 3841 2753 5946.", "3841 2753 5946"),  # an Aadhaar with a bad checksum
    ],
)
def test_a_weak_id_is_hidden_all_the_same(text, value):
    assert hidden(text, PiiFinder([IdShapes()])) == [value]


def test_the_phone_and_aadhaar_of_the_same_twelve_digits_are_one_finding():
    text = "call 919876543210 now"
    [found] = PiiFinder([IdShapes()]).find(text)
    assert text[found.start : found.end] == "919876543210"


# ---- Known values, the rules' own results ----


def test_known_values_are_hidden_with_no_detector_at_all():
    text = "Paid by VETRIVEL at the counter."
    assert hidden(text, PiiFinder([]), known=[(Kind.PERSON, "Vetrivel")]) == ["VETRIVEL"]
    assert hidden(text, PiiFinder([])) == []


def test_a_known_value_beats_a_name_in_kind_and_both_are_hidden():
    text = "Paid by Murugan Selvaraj."
    names = Fixed("n", Rank.NAME, (Kind.PERSON, 8, 15, 0.9))
    found = PiiFinder([names]).find(text, known=[(Kind.ADDRESS, "Murugan Selvaraj")])
    assert [(f.kind, text[f.start : f.end]) for f in found] == [(Kind.ADDRESS, "Murugan Selvaraj")]


# ---- Numbers and codes nobody explained ----


def test_unexplained_long_numbers_and_codes_are_hidden():
    t = "Ref 88123456 and TNRC88A1245 paid 1,905.60 on 15-11-2026"
    allowed = frozenset({"190560", "15112026"})
    assert hidden(t, PiiFinder([]), allowed=allowed) == ["88123456", "TNRC88A1245"]


def test_without_an_allowed_list_amounts_and_dates_are_hidden_too():
    t = "paid 1,905.60 on 15-11-2026"
    assert hidden(t, PiiFinder([])) == ["1,905.60", "15-11-2026"]


def test_what_is_hidden_as_a_number_or_a_code_says_so():
    t = "Ref 88123456 and TNRC88A1245"
    assert kinds(t, PiiFinder([])) == [(Kind.NUMBER, "88123456"), (Kind.CODE, "TNRC88A1245")]


def test_short_numbers_and_ordinary_words_are_left_alone():
    t = "Bill 12345 for 104 kWh at Rs 5.80, Sheet 2 of 3, LT-1, 5/5, 171/8, 2,400 Sq. Ft."
    assert hidden(t, PiiFinder([])) == []


def test_a_long_number_is_not_hidden_twice_when_something_found_it():
    t = "Phone 9876543210 today"
    assert kinds(t, PiiFinder([IdShapes()])) == [(Kind.PHONE, "9876543210")]


def test_a_number_that_a_name_only_half_covers_is_hidden_whole():
    t = "id 88123456 ok"
    half = Fixed("n", Rank.NAME, (Kind.PERSON, 3, 7, 0.9))
    assert hidden(t, PiiFinder([half])) == ["88123456"]


# ---- Language, failure and the network ----


def test_an_unknown_language_still_runs_every_detector():
    text = "Consumer No: 6049318275"
    assert hidden(text, PiiFinder([ContextDetector()]), language="xx") == ["6049318275"]


def test_a_detector_that_fails_stops_the_finder_and_leaks_nothing():
    class Broken:
        name, rank = "broken", Rank.NAME

        def find(self, text, language):
            raise ValueError(f"cannot read {text}")

    with pytest.raises(DetectorFailed) as stopped:
        PiiFinder([Broken()]).find("Murugan Selvaraj")
    assert "Murugan" not in str(stopped.value) and "broken" in str(stopped.value)
    assert stopped.value.__cause__ is None


def test_a_finder_never_looks_for_a_model_or_the_network(monkeypatch):
    """Presidio's own engine downloads a spaCy model when none is installed. Ours is not built."""
    import spacy

    def refuse(*args, **kwargs):
        raise AssertionError("the network or a model was used")

    monkeypatch.setattr(spacy, "load", refuse)
    monkeypatch.setattr(spacy.cli, "download", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    finder = PiiFinder([IdShapes(), ContextDetector()])
    assert hidden("Consumer No: 6049318275", finder) == ["6049318275"]


def test_a_finder_is_ready_unless_it_is_told_a_model_is_missing():
    assert PiiFinder([]).ready is True
    assert PiiFinder([], ready=False).ready is False
    assert PiiFinder([IdShapes()]).detectors[0].name == "id_shapes"


def test_a_finder_hides_the_same_characters_as_its_detectors_together_would():
    """Presidio only passes the detectors' findings on, so the benchmark could take the union of
    their spans for its Presidio rows. This is the check that those rows are true."""
    text = "Murugan Selvaraj, S/o. Chinnasamy, PAN ABCDE1234F, Consumer No: 6049318275"
    detectors = [IdShapes(), ContextDetector()]
    union = set()
    for detector in detectors:
        for found in detector.find(text, "en"):
            union |= set(range(found.start, found.end))
    covered = set()
    for found in PiiFinder(detectors).find(text):
        covered |= set(range(found.start, found.end))
    assert union <= covered
    # What it adds is what no detector explained: nothing here, the amounts being short.
    assert covered == union
