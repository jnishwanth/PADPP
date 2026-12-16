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


def test_a_finder_is_ready_only_when_every_detector_it_requires_is_in_it():
    """Fail closed: a finder built by hand, with nothing required, is not ready."""
    assert PiiFinder([]).ready is False
    assert PiiFinder([IdShapes()]).ready is False
    assert PiiFinder([IdShapes()], required=["id_shapes"]).ready is True
    assert PiiFinder([IdShapes()], required=["id_shapes", "gliner"]).ready is False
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


# ---- With the real models (skipped when they are not in the models folder) ----


def test_a_missing_model_means_not_ready(tmp_path):
    from padpp.privacy.finder import build_finder

    nothing = build_finder(models=tmp_path)
    assert not nothing.ready
    # What needs no model still works.
    assert hidden("Consumer No: 6049318275", nothing) == ["6049318275"]


def test_a_model_folder_without_the_finished_mark_is_not_used(tmp_path):
    from padpp.privacy.finder import build_finder
    from padpp.setup_models import CHITRAGUPTA_FOLDER, GLINER_FOLDER

    for name in (GLINER_FOLDER, CHITRAGUPTA_FOLDER):
        (tmp_path / name).mkdir()
        (tmp_path / name / "half").write_bytes(b"x")
    assert not build_finder(models=tmp_path).ready


def test_known_value_is_hidden_everywhere_including_parts(finder):
    t = "Paid by MURUGAN SELVARAJ. Murugan signed."
    assert hidden(t, finder, known=[(Kind.PERSON, "Murugan Selvaraj")]) == [
        "MURUGAN SELVARAJ",
        "Murugan",
    ]


def test_name_split_across_lines_is_fully_hidden(finder):
    t = "sold to Bapurao\nGaikwad on the west"
    assert hidden(t, finder) == ["Bapurao\nGaikwad"]


def test_unexplained_long_numbers_and_codes_are_hidden_with_the_real_finder(finder):
    t = "Ref 88123456 and TNRC88A1245 paid 1,905.60 on 15-11-2026"
    assert hidden(t, finder, allowed=frozenset({"190560", "15112026"})) == [
        "88123456",
        "TNRC88A1245",
    ]


def document_text(template: str, seed: int):
    """The text of a generated document as the service reads it, and its answers."""
    from benchmarks.pii_corpus import read_text
    from synthetic.generate import draw

    data, truth = draw(template, seed)
    return read_text(template, data)[0], truth


def share_hidden(text: str, finder, truth, kind: Kind) -> float:
    """The share of the places a value of this kind is printed whose every long word is hidden."""
    from benchmarks.pii_corpus import MIN_LENGTH, locate, words_of

    covered = bytearray(len(text))
    for found in finder.find(text):
        covered[found.start : found.end] = b"\1" * (found.end - found.start)
    words = words_of(text)
    places = [spans for k, value in truth.pii if k == kind.value for spans in locate(words, value)]
    assert places, "the text prints no value of this kind, so this proves nothing"
    ok = 0
    for spans in places:
        long = [s for s in spans if s[1] - s[0] >= MIN_LENGTH] or spans
        ok += all(all(covered[a:b]) for a, b in long)
    return ok / len(places)


def test_long_text_keeps_its_names(finder):
    from synthetic.generate import make

    sample = make("deed_multi_scan", 1)
    text, truth = document_text("deed_multi_scan", 1)
    assert sample.truth.pii == truth.pii
    assert share_hidden(text, finder, truth, Kind.PERSON) >= 0.95


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize(
    "template",
    [
        "bill_bescom",
        "bill_tangedco",
        "bill_tangedco_scan",
        "deed_simple",
        "deed_multi_scan",
        "deed_injection",
        "table_customers",
    ],
)
def test_every_address_in_a_document_is_fully_hidden(finder, template, seed):
    """Seed 1 of each template is the file in samples/, read before it is scanned. Side-by-side
    address boxes stay as separate lines on the page, with another box's words between them."""
    text, truth = document_text(template, seed)
    assert share_hidden(text, finder, truth, Kind.ADDRESS) == 1.0


# ---- Values the rules never named: what each layer finds must be hidden ----
# Fake values only: 4111 1111 1111 1111 is a card number that every payment test uses, and an
# account number starting 0000 is at no real bank (docs/test-data.md).


@pytest.mark.parametrize(
    "text,value",
    [
        ("Card 4111 1111 1111 1111 was charged on the bill.", "4111 1111 1111 1111"),
        ("Bank account: 0000 2804 1134 with SBI, Salem.", "0000 2804 1134"),
        ("A/c 0000 2804 1134 with SBI.", "0000 2804 1134"),
        ("UPI id murugan.s@examplebank was used.", "murugan.s@examplebank"),
    ],
)
def test_a_card_a_bank_account_and_a_upi_id_are_hidden_whole(finder, text, value):
    assert value in hidden(text, finder)


def test_a_date_of_birth_is_hidden_even_when_its_digits_are_allowed(finder):
    """The rules allow the digits of dates they recognised. A birth date is personal."""
    text = "Date of birth: 12-05-1980"
    assert "12-05-1980" in hidden(text, finder, allowed=frozenset({"12051980"}))


# ---- The safety net with no model: numbers printed in groups ----


@pytest.mark.parametrize(
    "text,value",
    [
        ("Card 4111 1111 1111 1111 was charged.", "4111 1111 1111 1111"),
        ("Account 0000 2804 1134 at SBI", "0000 2804 1134"),
        ("ref 123 456 789 done", "123 456 789"),
    ],
)
def test_a_number_printed_in_groups_is_hidden_as_one_number(text, value):
    assert hidden(text, PiiFinder([])) == [value]


def test_groups_are_one_number_only_when_each_has_three_to_five_digits_and_one_space_joins_them():
    for text in (
        "Units 104  3192  1200",  # table columns, two spaces apart
        "on 17 05 2026 at 5 pm",  # a date written with spaces
        "Rs 5.80 1020 per 2 units",  # an amount, a number and a count
        "Sheet 2 of 3, 104 kWh",
    ):
        assert hidden(text, PiiFinder([])) == []


def test_the_digits_of_a_grouped_number_can_be_allowed_as_a_whole():
    assert hidden("on 2026 1105", PiiFinder([]), allowed=frozenset({"20261105"})) == []


# ---- build_finder: which layers it holds, and when it is ready ----


def tools_with(tmp_path, names: str):
    import shutil

    from padpp.privacy.finder import DEFAULT_CONFIG

    config = tmp_path / "config"
    config.mkdir()
    # The real file's id_kind_order, with this test's list of models.
    order = (DEFAULT_CONFIG / "tools.yaml").read_text().split("id_kind_order:")[1]
    (config / "tools.yaml").write_text(f"pii_detectors: {names}\nid_kind_order:{order}")
    shutil.copytree(DEFAULT_CONFIG / "languages", config / "languages")
    return config


class FakeModel:
    def __init__(self, name):
        self.name, self.rank = name, Rank.NAME

    def find(self, text, language):
        return []


@pytest.fixture
def fake_models(monkeypatch, tmp_path):
    """A models folder with both folders finished, and loaders that make fakes."""
    import padpp.privacy.finder as module
    from padpp.setup_models import DONE

    fakes = {}
    for name, (folder, _) in module.MODEL_DETECTORS.items():
        (tmp_path / "models" / folder).mkdir(parents=True)
        (tmp_path / "models" / folder / DONE).write_text("ok")
        fakes[name] = (folder, lambda models, name=name: FakeModel(name))
    monkeypatch.setattr(module, "MODEL_DETECTORS", fakes)
    return tmp_path / "models", fakes


def test_the_built_finder_holds_the_id_and_context_layers_and_every_model_in_the_file(
    fake_models, tmp_path
):
    from padpp.privacy.finder import build_finder

    models, _ = fake_models
    finder = build_finder(models, tools_with(tmp_path, "[gliner, chitragupta]"))
    assert [d.name for d in finder.detectors] == ["id_shapes", "context", "gliner", "chitragupta"]
    assert finder.ready is True


def test_the_models_the_service_uses_are_the_ones_the_config_names():
    import yaml

    from padpp.privacy.finder import DEFAULT_CONFIG

    names = yaml.safe_load((DEFAULT_CONFIG / "tools.yaml").read_text())["pii_detectors"]
    assert names == ["gliner", "chitragupta"]


def test_a_model_that_fails_to_load_leaves_the_finder_not_ready(fake_models, tmp_path):
    import padpp.privacy.finder as module

    models, fakes = fake_models
    fakes["gliner"] = (fakes["gliner"][0], lambda models: 1 / 0)
    finder = module.build_finder(models, tools_with(tmp_path, "[gliner, chitragupta]"))
    assert [d.name for d in finder.detectors] == ["id_shapes", "context", "chitragupta"]
    assert finder.ready is False


def test_a_model_folder_that_is_missing_leaves_the_finder_not_ready(fake_models, tmp_path):
    import shutil

    import padpp.privacy.finder as module

    models, fakes = fake_models
    shutil.rmtree(models / fakes["chitragupta"][0])
    finder = module.build_finder(models, tools_with(tmp_path, "[gliner, chitragupta]"))
    assert finder.ready is False


def test_a_config_that_names_no_model_is_not_ready(fake_models, tmp_path):
    from padpp.privacy.finder import build_finder

    models, _ = fake_models
    assert build_finder(models, tools_with(tmp_path, "[]")).ready is False


def test_a_config_naming_a_model_we_do_not_have_is_refused(fake_models, tmp_path):
    from padpp.privacy.finder import build_finder

    models, _ = fake_models
    with pytest.raises(ValueError, match="pii_detectors"):
        build_finder(models, tools_with(tmp_path, "[nothing]"))


# ---- Each model is really in the built finder ----
# One value that only GLiNER finds and one that only Chitragupta finds, so that a finder built
# without either of them fails here and not only in how long it takes.

ONLY_GLINER = ("Person to contact: Machhindra Kamthe, Ward 7, Tumakuru", "Ward 7, Tumakuru")
ONLY_CHITRAGUPTA = ("मुरुगन सेल्वराज ने भुगतान किया", "मुरुगन सेल्वराज")


def without(finder, name):
    return PiiFinder([d for d in finder.detectors if d.name != name])


@pytest.mark.parametrize(
    "layer,sample", [("gliner", ONLY_GLINER), ("chitragupta", ONLY_CHITRAGUPTA)]
)
def test_a_value_only_one_model_finds_is_hidden_by_the_built_finder_and_not_without_it(
    finder, layer, sample
):
    text, value = sample
    assert [d.name for d in finder.detectors] == ["id_shapes", "context", "gliner", "chitragupta"]
    assert value in hidden(text, finder)
    assert value not in hidden(text, without(finder, layer))


def test_a_name_at_the_end_of_a_dense_piece_is_found_by_the_real_models(finder):
    """1,100 characters of short noisy words are over 700 tokens, and Chitragupta reads 512.
    Without the cut, the name at the end is dropped by it without a word."""
    text = ("0l 5S 8B rn e1 " * 200)[:1100] + " Murugan Selvaraj."
    chitragupta = next(d for d in finder.detectors if d.name == "chitragupta")
    found = chitragupta.find(text, "en")
    assert "Murugan Selvaraj" in [text[f.start : f.end] for f in found]


# ---- The words come from the config folder the finder is given ----


def test_the_finder_reads_its_words_from_the_config_folder_it_is_given(fake_models, tmp_path):
    """The service is given a config folder (PADPP_CONFIG_FOLDER). A label added there must be
    heard, whatever sits beside the code."""

    from padpp.privacy.finder import DEFAULT_CONFIG, build_finder

    models, _ = fake_models
    config = tools_with(tmp_path, "[gliner, chitragupta]")
    english = config / "languages" / "en.yaml"
    words = english.read_text("utf-8")
    assert "  CONSUMER_NO:\n    - consumer no\n" in words
    english.write_text(
        words.replace(
            "  CONSUMER_NO:\n    - consumer no\n",
            "  CONSUMER_NO:\n    - zzkundennummer\n    - consumer no\n",
            1,
        ),
        "utf-8",
    )
    text = "zzkundennummer: 4821"
    assert hidden(text, build_finder(models, config)) == ["4821"]
    assert hidden(text, build_finder(models, DEFAULT_CONFIG)) == []


# ---- When ID pieces merge, the most sensitive kind gives the stretch its kind ----


@pytest.mark.parametrize(
    "text",
    [
        "Mobile/Aadhaar: +91-90000-00012/3841-2753-5946",
        "Mail: kala@example.com/384127535946 end",
    ],
)
def test_an_aadhaar_joined_to_another_id_gives_the_whole_stretch_its_kind(text):
    found = PiiFinder([IdShapes()]).find(text)
    assert [f.kind for f in found] == [Kind.AADHAAR]


def test_the_order_of_sensitivity_is_kept_in_config_not_in_code(tmp_path):
    from padpp.privacy.finder import PiiFinder as Finder

    text = "Mobile/Aadhaar: +91-90000-00012/3841-2753-5946"
    # A file that ranks PHONE above AADHAAR gives the other answer, so the order is read from it.
    reordered = Finder([IdShapes()], id_order=[Kind.PHONE, Kind.AADHAAR])
    assert [f.kind for f in reordered.find(text)] == [Kind.PHONE]


def test_the_configured_order_starts_with_aadhaar_and_lists_every_id_kind():
    from padpp.privacy.finder import DEFAULT_CONFIG, read_id_order

    order = read_id_order(DEFAULT_CONFIG)
    assert order[0] is Kind.AADHAAR and order.index(Kind.PAN) < order.index(Kind.PHONE)
    assert {Kind.AADHAAR, Kind.PAN, Kind.GSTIN, Kind.IFSC, Kind.PHONE, Kind.EMAIL} <= set(order)


def test_ids_still_give_way_to_nothing_else_a_longer_name_piece_does_not_win():
    text = "xx Kala 3841-2753-5946 yy"
    name = Fixed("n", Rank.NAME, (Kind.PERSON, 0, 22, 0.99))
    assert kinds(text, PiiFinder([IdShapes(), name]))[0][0] is Kind.AADHAAR


# ---- Presidio must not let one detector's score cancel another's layer ----


class FakeAadhaar:
    """A detector of the NAME layer that finds an Aadhaar with a higher score than the ID rules'."""

    name, rank = "fake_model", Rank.NAME

    def __init__(self, text, value):
        at = text.index(value)
        self.span = (at, at + len(value))

    def find(self, text, language):
        return [Finding(Kind.AADHAAR, *self.span, Source.local_model, 0.99)]


@pytest.mark.parametrize(
    "text,value",
    [
        ("Mobile/Aadhaar: +91-90000-00012/3841-2753-5946", "3841-2753-5946"),
        ("Mail: kala@example.com/384127535946 end", "384127535946"),
    ],
)
def test_a_higher_scoring_model_aadhaar_does_not_cancel_the_id_layers_piece(text, value):
    finder = PiiFinder([IdShapes(), FakeAadhaar(text, value)])
    [found] = finder.find(text)
    assert found.kind is Kind.AADHAAR
    # The ID rules found it too, so the stretch is theirs: a deterministic finding.
    assert found.layer is Source.deterministic


def test_a_model_piece_of_a_sensitive_kind_wins_over_a_longer_less_sensitive_id_piece():
    text = "Mail: kala@example.com/384127535946 end"
    # Only the model finds the Aadhaar here: no ID rules, an email from a fake ID layer.
    email = Fixed("ids", Rank.ID, (Kind.EMAIL, 6, 35, 0.95))
    [found] = PiiFinder([email, FakeAadhaar(text, "384127535946")]).find(text)
    assert found.kind is Kind.AADHAAR


def test_the_two_strings_come_out_aadhaar_with_the_real_models(finder):
    for text in (
        "Mobile/Aadhaar: +91-90000-00012/3841-2753-5946",
        "Mail: kala@example.com/384127535946 end",
    ):
        assert [f.kind for f in finder.find(text)] == [Kind.AADHAAR]


# ---- ready can be forced off, never on ----


def test_ready_can_be_forced_to_false_and_never_to_true():
    finder = PiiFinder([IdShapes()], required=["id_shapes"])
    assert finder.ready is True
    finder.ready = False
    assert finder.ready is False
    with pytest.raises(ValueError):
        finder.ready = True
    assert finder.ready is False  # a refused change leaves it off


@pytest.mark.parametrize("value", [True, 1, "yes", None])
def test_ready_refuses_anything_but_false(value):
    finder = PiiFinder([IdShapes()], required=["id_shapes"])
    with pytest.raises(ValueError):
        finder.ready = value
    assert finder.ready is True


def test_a_finder_forced_off_still_finds_what_its_layers_find():
    finder = PiiFinder([IdShapes()], required=["id_shapes"])
    finder.ready = False
    assert hidden("call 9876543210", finder) == ["9876543210"]


# ---- The models are loaded once per process, whatever the config folder ----


def _sub(tmp_path, name):
    (tmp_path / name).mkdir()
    return tmp_path / name


@pytest.fixture
def counted_models(fake_models):
    """The fake loaders, wrapped to count how often each model is loaded."""
    models, fakes = fake_models
    calls = []

    def counting(name, load):
        def counted(folder):
            calls.append(name)
            return load(folder)

        return counted

    for name, (folder, load) in fakes.items():
        fakes[name] = (folder, counting(name, load))
    return models, calls


def test_two_config_folders_with_one_models_folder_load_each_model_once(counted_models, tmp_path):
    """Each model is 3 to 4 GB. A service with a config folder of its own (every test makes
    one) must not load a second copy."""
    from padpp.privacy.finder import build_finder

    models, calls = counted_models
    first = build_finder(models, tools_with(_sub(tmp_path, "one"), "[gliner, chitragupta]"))
    second = build_finder(models, tools_with(_sub(tmp_path, "two"), "[gliner, chitragupta]"))
    assert sorted(calls) == ["chitragupta", "gliner"]
    assert first.ready and second.ready
    assert first.detectors[2] is second.detectors[2]


def test_services_with_two_config_folders_load_each_model_once(counted_models, env, tmp_path):
    import shutil

    from padpp.services import build_services
    from padpp.settings import Settings

    models, calls = counted_models
    # Two whole copies of config/, which names both models.
    other = tmp_path / "other"
    shutil.copytree(env["PADPP_CONFIG_FOLDER"], other)
    for config in (env["PADPP_CONFIG_FOLDER"], str(other)):
        settings = Settings.from_env(
            env | {"PADPP_MODELS_FOLDER": str(models), "PADPP_CONFIG_FOLDER": config}
        )
        assert build_services(settings).get_finder().ready
    assert sorted(calls) == ["chitragupta", "gliner"]


def test_a_second_config_folder_gets_its_own_words_but_the_same_models(counted_models, tmp_path):
    from padpp.privacy.finder import build_finder

    models, calls = counted_models
    plain = tools_with(_sub(tmp_path, "plain"), "[gliner, chitragupta]")
    changed = tools_with(_sub(tmp_path, "changed"), "[gliner, chitragupta]")
    english = changed / "languages" / "en.yaml"
    english.write_text(
        english.read_text("utf-8").replace(
            "  CONSUMER_NO:\n    - consumer no\n",
            "  CONSUMER_NO:\n    - zzkundennummer\n    - consumer no\n",
            1,
        ),
        "utf-8",
    )
    first = build_finder(models, plain)
    second = build_finder(models, changed)
    text = "zzkundennummer: 4821"
    assert hidden(text, first) == []
    assert hidden(text, second) == ["4821"]
    assert sorted(calls) == ["chitragupta", "gliner"]


def test_a_model_that_failed_to_load_is_tried_again_by_the_next_finder(counted_models, tmp_path):
    """Only a model that loaded is kept, so a finder that is not ready is not kept either."""
    import padpp.privacy.finder as module

    models, calls = counted_models
    config = tools_with(tmp_path, "[gliner, chitragupta]")
    folder, load = module.MODEL_DETECTORS["gliner"]
    module.MODEL_DETECTORS["gliner"] = (folder, lambda m: 1 / 0)
    assert module.build_finder(models, config).ready is False
    module.MODEL_DETECTORS["gliner"] = (folder, load)
    assert module.build_finder(models, config).ready is True
    assert calls.count("chitragupta") == 1


# ---- A model's "person" made only of role, office and place words is not a person ----
# GLiNER and Chitragupta tag "Vendor", "BESCOM" and "Governor of Karnataka" as people. Hidden at
# one place and printed at another, such a word makes the gateway's last scan block every prompt.


class Phrases:
    """A stand-in name model: every place the text prints one of these, as a PERSON."""

    name, rank = "phrases", Rank.NAME

    def __init__(self, *phrases, kind=Kind.PERSON):
        self.phrases, self.kind = phrases, kind

    def find(self, text, language):
        import re

        return [
            Finding(self.kind, m.start(), m.end(), Source.local_model, 0.9)
            for phrase in self.phrases
            for m in re.finditer(re.escape(phrase), text)
        ]


ROLES_AND_OFFICES = (
    "The Vendor sold it to the PURCHASER. By order of the Governor of Karnataka, "
    "Deputy Secretary to Government."
)


def test_a_model_person_made_only_of_role_office_and_state_words_is_not_hidden():
    model = Phrases(
        "Vendor", "PURCHASER", "Governor of Karnataka", "Deputy Secretary to Government"
    )
    assert hidden(ROLES_AND_OFFICES, PiiFinder([model])) == []


@pytest.mark.parametrize(
    "found,name",
    [
        ("Vendor Ramesh Kumar", "Ramesh Kumar"),
        ("Governor Iyer", "Iyer"),
        ("Karnataka Sharma", "Sharma"),
    ],
)
def test_a_model_person_with_any_other_word_in_it_still_has_that_word_hidden(found, name):
    text = f"Signed: {found}, on the date below."
    assert hidden(text, PiiFinder([Phrases(found)])) == [name]


def test_only_a_models_person_is_let_go_never_another_layer_or_kind():
    text = "The Vendor of Karnataka."
    context = Fixed("c", Rank.CONTEXT, (Kind.PERSON, 4, 10, 0.9))
    assert hidden(text, PiiFinder([context])) == ["Vendor"]
    assert hidden(text, PiiFinder([Phrases("Karnataka", kind=Kind.ADDRESS)])) == ["Karnataka"]


def test_the_built_finder_knows_every_board_name_from_the_config_folder(fake_models, tmp_path):
    """A new board is one file in config/boards/, so its name is not a person either."""
    import shutil

    from padpp.privacy.finder import DEFAULT_CONFIG, build_finder

    models, fakes = fake_models
    text = "BESCOM bill. Paid at the ZZPOWERCO office. Sri Ramesh Kumar, consumer."
    model = Phrases("BESCOM", "ZZPOWERCO", "Ramesh Kumar")
    fakes["gliner"] = (fakes["gliner"][0], lambda models: model)
    config = tools_with(tmp_path, "[gliner, chitragupta]")
    shutil.copytree(DEFAULT_CONFIG / "boards", config / "boards")
    (config / "boards" / "zzpowerco.yaml").write_text(
        "board_name: ZZPOWERCO\nstate: Goa\nrecognise: [ZZPOWERCO]\n", "utf-8"
    )
    assert hidden(text, build_finder(models, config)) == ["Ramesh Kumar"]


# ---- A label at the edge of a model's person is left out of it ----
# The model took in the label: "Owner Nagarathna Shetty". Its part "owner" then matched the field
# name owner_name in the prompt's field list, and the last scan blocked the call.


def test_a_label_the_model_took_into_a_name_is_left_out_and_the_name_is_hidden():
    text = "Owner Nagarathna Shetty"
    assert hidden(text, PiiFinder([Phrases(text)])) == ["Nagarathna Shetty"]


def test_a_role_after_a_name_is_left_out_too():
    text = "Signed by Ramesh Kumar, Vendor, today."
    assert hidden(text, PiiFinder([Phrases("Ramesh Kumar, Vendor")])) == ["Ramesh Kumar"]


def test_digits_beside_a_label_stay_hidden_when_the_label_is_left_out():
    text = "Vendor 99887766 Ramesh Kumar"
    [shown] = hidden(text, PiiFinder([Phrases(text)]))
    assert "99887766 Ramesh Kumar" in shown and "Vendor" not in shown


# ---- A public notice prints the address of the office that issued it ----
# GLiNER tagged "Karnataka Government Secretariat, Multi-storied Building, Bangalore" as an
# address, so a circular with nothing personal in it was INTERNAL, never PUBLIC.

OFFICE = "Karnataka Government Secretariat,\n   Multi-storied Building,\n   Bangalore"
NOTICE = f"Issued from the {OFFICE} on the date above."


def test_in_a_notice_an_office_address_a_model_found_is_not_hidden():
    model = Phrases(OFFICE, kind=Kind.ADDRESS)
    assert hidden(NOTICE, PiiFinder([model]), offices_public=True) == []


def test_elsewhere_the_same_office_address_is_hidden():
    model = Phrases(OFFICE, kind=Kind.ADDRESS)
    assert hidden(NOTICE, PiiFinder([model])) == [OFFICE]


def test_in_a_notice_a_home_address_is_still_hidden():
    home = "No. 12, 3rd Cross, Gandhi Nagar, Mysuru"
    text = f"Objections may be sent to the owner at {home}."
    model = Phrases(home, kind=Kind.ADDRESS)
    assert hidden(text, PiiFinder([model]), offices_public=True) == [home]


def test_in_a_notice_an_office_address_found_by_another_layer_is_still_hidden():
    at = NOTICE.index(OFFICE)
    context = Fixed("c", Rank.CONTEXT, (Kind.ADDRESS, at, at + len(OFFICE), 0.9))
    assert hidden(NOTICE, PiiFinder([context]), offices_public=True) == [OFFICE]


# ---- An Act cited by its number and year is not a personal number ----
# Chitragupta tagged "16 of 1908" in "Central Act 16 of 1908" as a number, so a circular's
# summary showed "Central Act <NUMBER_1>" and the circular could not go out as written.


@pytest.mark.parametrize(
    "text,cited",
    [
        ("the Registration Act, 1908 (Central Act 16 of 1908), the Government", "16 of 1908"),
        ("under the Karnataka Stamp Act No. 34 of 1957 as amended", "34 of 1957"),
        ("as said in Section 3 of 2005 rules", "3 of 2005"),
    ],
)
def test_an_act_cited_by_number_and_year_is_not_hidden(text, cited):
    assert hidden(text, PiiFinder([Phrases(cited, kind=Kind.NUMBER)])) == []


def test_each_half_of_a_cited_number_and_year_is_not_hidden_when_the_model_splits_them():
    """The model tagged "16" and "1908" apart where a line broke before the number: still a law,
    not a personal number. Left hidden, the other 1908 in the notice shows and the last scan blocks it."""
    text = "the Registration Act, 1908 (Central Act\n 16 of 1908), the Government"
    number, last = text.index("16"), text.rindex("1908")
    both = Fixed(
        "m", Rank.NAME, (Kind.NUMBER, number, number + 2, 0.9), (Kind.NUMBER, last, last + 4, 0.9)
    )
    assert hidden(text, PiiFinder([both])) == []
    last = text.rindex("1908")
    year = Fixed("m", Rank.NAME, (Kind.NUMBER, last, last + 4, 0.9))
    assert hidden(text, PiiFinder([year])) == []


def test_a_lone_number_before_of_and_a_year_with_no_citation_word_is_still_hidden():
    text = "Paid 16 of 1908 dues."
    at = text.index("16")
    model = Fixed("m", Rank.NAME, (Kind.NUMBER, at, at + 2, 0.9))
    assert hidden(text, PiiFinder([model])) == ["16"]


def test_the_same_shape_with_no_citation_word_before_it_is_hidden():
    text = "Paid 16 of 1908 dues."
    assert hidden(text, PiiFinder([Phrases("16 of 1908", kind=Kind.NUMBER)])) == ["16 of 1908"]


def test_a_citation_found_by_another_layer_is_still_hidden():
    text = "Central Act 16 of 1908"
    at = text.index("16")
    context = Fixed("c", Rank.CONTEXT, (Kind.NUMBER, at, len(text), 0.9))
    assert hidden(text, PiiFinder([context])) == ["16 of 1908"]


# ---- The safety net reads any dash or an invisible break between groups ----


@pytest.mark.parametrize(
    "number",
    [
        "3120 – 4550 – 1299",  # en dashes with spaces
        "3120 - 4550 - 1299",
        "8812–3456",
        "8812­3456",  # soft hyphen
        "8812\u200b3456",  # zero-width space
        "8812_3456",
    ],
)
def test_the_safety_net_reads_a_number_with_any_dash_or_an_invisible_break_as_one(number):
    assert hidden(f"A/c {number} paid", PiiFinder([])) == [number]
