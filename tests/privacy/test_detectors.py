"""The detectors one by one. The models are replaced by fakes except in the tests that say so."""

import subprocess
import sys

import pytest

from padpp.models import Kind, Source
from padpp.privacy.detectors.gliner_names import GlinerNames, windows
from padpp.privacy.detectors.spacy_names import SpacyNames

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
