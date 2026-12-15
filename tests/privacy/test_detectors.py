"""The detectors one by one. The models are replaced by fakes except in the tests that say so."""

import subprocess
import sys

import pytest

from padpp.languages import available_languages, get_language
from padpp.models import Kind, Source
from padpp.privacy.detectors.base import Rank
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.gliner_names import GlinerNames, windows
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.detectors.known import KnownValues
from padpp.privacy.detectors.spacy_names import SpacyNames


def values(detector, text: str, language: str = "en") -> list[tuple[Kind, str]]:
    return [(f.kind, text[f.start : f.end]) for f in detector.find(text, language)]


# ---- ID shapes: the checks of Task 5, as a layer ----


def test_id_shapes_find_a_pan_with_no_label_and_say_how_sure_they_are():
    text = "The receipt quotes ABCDE1234F and was paid in cash."
    [found] = IdShapes().find(text, "en")
    assert (found.kind, text[found.start : found.end]) == (Kind.PAN, "ABCDE1234F")
    assert found.layer is Source.deterministic and found.score > 0.5
    assert IdShapes().rank is Rank.ID


def test_id_shapes_read_an_unknown_language_as_english():
    assert values(IdShapes(), "mail a@example.com", "xx") == [(Kind.EMAIL, "a@example.com")]


# ---- Context: a word that gives the value away ----


@pytest.mark.parametrize(
    "text,kind,value",
    [
        ("Consumer No: 6049318275", Kind.CONSUMER_NO, "6049318275"),
        ("Service Connection Number 00-764-565-0565 Name", Kind.CONSUMER_NO, "00-764-565-0565"),
        ("Meter No. ZZ2243598 read", Kind.METER_NO, "ZZ2243598"),
        ("Account Number: 0000 2804 1134 at", Kind.NUMBER, "0000 2804 1134"),
        ("S/o. Chinnasamy, aged 58", Kind.PERSON, "Chinnasamy"),
        ("Priya d/o Vetrivel Rajan aged 30", Kind.PERSON, "Vetrivel Rajan"),
        ("North by : Land belonging to Palaniammal", Kind.PERSON, "Palaniammal"),
        ("belonging to Thiru. S. Manimaran on the south", Kind.PERSON, "S. Manimaran"),
        (
            "having purchased it from Tmt. Thenmozhi Ilango by a sale",
            Kind.PERSON,
            "Thenmozhi Ilango",
        ),
        ("NORTH BY - Palaniammal\nSOUTH BY - road", Kind.PERSON, "Palaniammal"),
        ("Thiru. P. S. Venkatachalam, S/o. P. Sundaram", Kind.PERSON, "P. S. Venkatachalam"),
        ("Sri. Basavaraj Hiremath, Under Secretary", Kind.PERSON, "Basavaraj Hiremath"),
        (
            "residing at No. 14, Kamarajar Street, Velachery, Chennai - 600042, hereinafter",
            Kind.ADDRESS,
            "No. 14, Kamarajar Street, Velachery, Chennai - 600042",
        ),
        (
            "residing at Flat A1, Vaigai Enclave, Salem -\n636455, holding PAN",
            Kind.ADDRESS,
            "Flat A1, Vaigai Enclave, Salem -\n636455",
        ),
        (
            "Smt. Kala, resident of Door 9, Gandhi Road, Erode, aged 40",
            Kind.ADDRESS,
            "Door 9, Gandhi Road, Erode",
        ),
    ],
)
def test_context_finds_the_value_after_its_word(text, kind, value):
    assert (kind, value) in values(ContextDetector(), text)


def test_context_finds_exactly_the_value_in_the_brief():
    hidden = [t for _, t in values(ContextDetector(), "Consumer No: 6049318275")]
    assert hidden == ["6049318275"]


@pytest.mark.parametrize(
    "text",
    [
        "North by : Land belonging to the temple",  # no name, only a lower-case word
        "North by : Vacant land left for a park",  # not a name: "land" is lower case
        "Consumer No: unknown",  # no digits, so no number
        "purchased from the Vendor",
        "S/o",  # nothing after it
    ],
)
def test_context_leaves_alone_what_has_no_value(text):
    found = values(ContextDetector(), text)
    assert not [f for f in found if f[0] in (Kind.PERSON, Kind.CONSUMER_NO, Kind.METER_NO)]


def test_a_name_stops_at_a_comma_a_digit_or_a_lower_case_word():
    text = "S/o. Muthu Kumar Rao, 45 years; D/o Meena Devi aged 9"
    assert [t for _, t in values(ContextDetector(), text)] == ["Muthu Kumar Rao", "Meena Devi"]


def test_an_address_after_a_relative_s_name_is_found_though_nothing_says_residing():
    text = (
        "1. Lakshmikanth Gowda, S/o. Thimmegowda, No. 95/7, Thendral Nagar, Omalur, Salem - 636455"
    )
    found = values(ContextDetector(), text)
    assert (Kind.ADDRESS, "No. 95/7, Thendral Nagar, Omalur, Salem - 636455") in found
    assert (Kind.PERSON, "Thimmegowda") in found


def test_a_name_followed_by_a_comma_and_a_plain_word_is_not_followed_by_an_address():
    found = values(ContextDetector(), "S/o. Thimmegowda, a farmer, No. 95/7 Salem - 636455")
    assert not [f for f in found if f[0] is Kind.ADDRESS]


def test_an_address_without_a_pin_code_ends_at_a_stop_word_or_the_end_of_the_paragraph():
    text = "residing at 5 Gandhi Road, Erode, hereinafter called\n\nresiding at 7 Nehru Road, Salem"
    assert [t for _, t in values(ContextDetector(), text)] == [
        "5 Gandhi Road, Erode",
        "7 Nehru Road, Salem",
    ]


def test_context_words_come_from_the_language_file_not_from_the_code():
    english = get_language("en")
    assert "s/o" in english.name_triggers and "residing at" in english.address_triggers
    assert "north by" in english.name_alone_triggers and "thiru" in english.titles
    assert "consumer no" in english.number_labels["CONSUMER_NO"]
    assert available_languages()[0] == "en"


# ---- Known values: what the rules already read ----


def test_a_known_value_is_found_everywhere_including_its_parts():
    text = "Paid by MURUGAN SELVARAJ. Murugan signed."
    found = values(KnownValues([(Kind.PERSON, "Murugan Selvaraj")]), text)
    assert [t for _, t in found] == [
        "MURUGAN SELVARAJ",
        "MURUGAN",
        "SELVARAJ",
        "Murugan",
    ]  # by start, longest first
    assert {kind for kind, _ in found} == {Kind.PERSON}


def test_a_known_value_is_found_however_it_is_spaced_and_broken_across_lines():
    text = "Aadhaar 3841-2753-5946 and 384127535946 and 3841\n2753 5946."
    found = values(KnownValues([(Kind.AADHAAR, "3841 2753 5946")]), text)
    assert [t for _, t in found] == ["3841-2753-5946", "384127535946", "3841\n2753 5946"]


def test_the_parts_of_a_name_that_are_too_short_are_not_looked_for():
    text = "V and B and Sawant"
    assert [t for _, t in values(KnownValues([(Kind.PERSON, "V. B. Sawant")]), text)] == ["Sawant"]


def test_a_known_value_inside_a_longer_word_is_not_found():
    assert values(KnownValues([(Kind.PERSON, "Ravi Kumar")]), "Ravikumarasamy and Ravikumar2") == []


def test_a_known_value_too_short_to_tell_apart_is_not_looked_for():
    assert values(KnownValues([(Kind.NUMBER, "5"), (Kind.PERSON, "")]), "5 and 55 and 5") == []


def test_known_values_have_the_second_rank():
    assert KnownValues([]).rank is Rank.KNOWN and ContextDetector().rank is Rank.CONTEXT


# ---- GLiNER: names and addresses, in pieces ----


def test_a_text_is_cut_in_pieces_of_1200_starting_800_apart():
    text = "x" * 3000
    pieces = windows(text)
    assert [(start, len(piece)) for start, piece in pieces] == [
        (0, 1200),
        (800, 1200),
        (1600, 1200),
        (2400, 600),
    ]


def test_a_short_text_is_one_piece_and_an_empty_one_is_none():
    assert windows("short") == [(0, "short")]
    assert windows("") == []


def test_the_last_piece_is_not_repeated_inside_the_one_before():
    """The piece from 800 ends at 2000, the end of the text. One starting at 1600 would hold
    only what that piece holds."""
    pieces = windows("x" * 2000)
    assert [start for start, _ in pieces] == [0, 800]


class FakeGliner:
    """Writes down what it is asked and answers from a list, one answer for each piece."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def predict_entities(self, text, labels, threshold):
        self.asked.append((text, labels, threshold))
        return self.answers.pop(0) if self.answers else []


def entity(start, end, label, score=0.9):
    return {"start": start, "end": end, "label": label, "score": score, "text": "ignored"}


def test_gliner_gets_the_two_labels_and_the_threshold_and_no_line_breaks():
    model = FakeGliner()
    text = "sold to Bapurao\nGaikwad on\r\nthe west"
    GlinerNames(model).find(text, "en")
    [(sent, labels, threshold)] = model.asked
    assert labels == ["name", "location address"]
    assert threshold == 0.3
    assert "\n" not in sent and "\r" not in sent
    assert len(sent) == len(text)  # so that a place in it is a place in the text


def test_an_entity_is_a_finding_in_the_text_not_in_the_piece():
    text = "a" * 800 + " Murugan Selvaraj lives at No. 5, Salem - 636455 " + "b" * 800
    # The second piece starts at 800, so the name is at 1 to 17 in it.
    model = FakeGliner([], [entity(1, 17, "name", 0.97), entity(27, 48, "location address")])
    found = GlinerNames(model).find(text, "en")
    assert [(f.kind, text[f.start : f.end]) for f in found] == [
        (Kind.PERSON, "Murugan Selvaraj"),
        (Kind.ADDRESS, "No. 5, Salem - 636455"),
    ]
    assert all(f.layer is Source.local_model for f in found)
    assert found[0].score == pytest.approx(0.97)


def test_a_label_that_was_not_asked_for_is_ignored():
    found = GlinerNames(FakeGliner([entity(0, 3, "company")])).find("Foo Bar", "en")
    assert found == []


def test_a_name_across_a_line_break_is_one_finding():
    text = "sold to Bapurao\nGaikwad on the west"
    model = FakeGliner([entity(8, 23, "name")])
    [found] = GlinerNames(model).find(text, "en")
    assert text[found.start : found.end] == "Bapurao\nGaikwad"


# ---- spaCy ----


class FakeSpan:
    def __init__(self, start, end, label):
        self.start_char, self.end_char, self.label_ = start, end, label


class FakeNlp:
    def __init__(self, *spans):
        self.spans = spans

    def __call__(self, text):
        return type("Doc", (), {"ents": [FakeSpan(*s) for s in self.spans]})()


def test_spacy_people_and_places_are_findings_and_the_rest_is_not():
    text = "Ravi paid Acme in Chennai on Monday near Marina Beach"
    nlp = FakeNlp(
        (0, 4, "PERSON"),
        (10, 14, "ORG"),
        (18, 25, "GPE"),
        (29, 35, "DATE"),
        (41, 53, "FAC"),
    )
    found = SpacyNames(nlp).find(text, "en")
    assert [(f.kind, text[f.start : f.end]) for f in found] == [
        (Kind.PERSON, "Ravi"),
        (Kind.PLACE, "Chennai"),
        (Kind.PLACE, "Marina Beach"),
    ]
    assert all(f.layer is Source.local_model for f in found)


# ---- The real models ----


def test_the_real_gliner_finds_a_name_and_an_address(gliner):
    text = "Paid by Murugan Selvaraj, residing at No. 14, Kamarajar Street, Velachery, Chennai"
    found = GlinerNames(gliner).find(text, "en")
    assert Kind.PERSON in {f.kind for f in found}
    assert "Murugan Selvaraj" in [text[f.start : f.end] for f in found]
    assert any(f.kind is Kind.ADDRESS and "Kamarajar" in text[f.start : f.end] for f in found)


def test_the_real_spacy_finds_a_name(models):
    from padpp.privacy.detectors.spacy_names import load_spacy

    text = "Ravi Kumar went to Chennai yesterday."
    found = SpacyNames(load_spacy(models)).find(text, "en")
    assert "Ravi Kumar" in [text[f.start : f.end] for f in found]


def test_weights_load_in_safe_mode(models, monkeypatch):
    """Older GLiNER files are pickles, which can run code when loaded. `weights_only` makes the
    loader read numbers only."""
    import torch

    from padpp.privacy.detectors.gliner_names import load_gliner

    calls = []
    real = torch.load

    def spy(*args, **kwargs):
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(torch, "load", spy)
    load_gliner(models)
    assert calls, "the weights were not loaded with torch.load, so this proves nothing"
    assert all(call.get("weights_only", True) for call in calls)


def test_gliner_loads_with_no_network_and_an_empty_cache(models, tmp_path):
    """The loader may fetch the tokenizer of GLiNER's base model. Here the cache is empty and
    the library is offline, so a fetch would fail. It is a new process, because the libraries
    read their offline setting when they are first imported."""
    script = (
        "from pathlib import Path\n"
        "from padpp.privacy.detectors.gliner_names import load_gliner\n"
        f"model = load_gliner(Path({str(models)!r}))\n"
        "print(len(model.predict_entities('Ravi Kumar', ['name'], threshold=0.3)) >= 0)\n"
    )
    env = {
        "PATH": "/usr/bin:/bin",
        "HF_HOME": str(tmp_path / "empty-cache"),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HOME": str(tmp_path),
        "VIRTUAL_ENV": "",
    }
    done = subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().endswith("True")
    assert not (tmp_path / "empty-cache").exists() or not any((tmp_path / "empty-cache").rglob("*"))
