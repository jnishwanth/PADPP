"""The detectors one by one. The models are replaced by fakes except in the tests that say so."""

import itertools
import os
import subprocess
import sys

import pytest

from padpp.languages import available_languages, get_language
from padpp.models import Kind, Source
from padpp.privacy.detectors.base import Rank
from padpp.privacy.detectors.chitragupta_names import ChitraguptaNames
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.gliner_names import GlinerNames, windows
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.detectors.known import KnownValues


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


@pytest.mark.parametrize(
    "text,kind,value",
    [
        ("Bank account: 0000 2804 1134 with SBI", Kind.NUMBER, "0000 2804 1134"),
        ("A/c 0000 2804 1134 with SBI.", Kind.NUMBER, "0000 2804 1134"),
        ("Savings account 0000280411 at", Kind.NUMBER, "0000280411"),
        ("Card No 4111 1111 1111 1111 expires", Kind.NUMBER, "4111 1111 1111 1111"),
        ("Date of birth: 12-05-1980", Kind.NUMBER, "12-05-1980"),
        ("DOB 12/05/1980.", Kind.NUMBER, "12/05/1980"),
        ("UPI id murugan.s@examplebank was used.", Kind.CODE, "murugan.s@examplebank"),
        ("Pay to VPA: kala@examplebank, then", Kind.CODE, "kala@examplebank"),
    ],
)
def test_context_finds_accounts_cards_birth_dates_and_upi_ids_by_their_label(text, kind, value):
    assert (kind, value) in values(ContextDetector(), text)


@pytest.mark.parametrize(
    "text,value",
    [
        # A TANGEDCO bill's section office serves one town, so it says where the customer lives.
        (" Section                                PERUNDURAI        Name   X", "PERUNDURAI"),
        ("Section: Gobichettipalayam\n", "Gobichettipalayam"),
    ],
)
def test_context_finds_a_place_by_its_label(text, value):
    assert (Kind.PLACE, value) in values(ContextDetector(), text)


@pytest.mark.parametrize("text", ["under Section 17 of the Act", "Section office: see below"])
def test_a_place_label_wants_a_name_of_a_place(text):
    # A number is not a place, and a word in small letters is not a name.
    assert [v for k, v in values(ContextDetector(), text) if k is Kind.PLACE] == []


def test_a_label_with_no_value_after_it_finds_nothing():
    for text in ("Date of birth: not given", "UPI id is optional", "account of the board"):
        assert values(ContextDetector(), text) == []


@pytest.mark.parametrize(
    "text,kind,value",
    [
        ("Consumer No: ६०४९३१८२७५ was", Kind.CONSUMER_NO, "६०४९३१८२७५"),  # Devanagari digits
        ("Consumer No: ௬௦௪௯௩௧௮ was", Kind.CONSUMER_NO, "௬௦௪௯௩௧௮"),  # Tamil digits
        ("Meter No. ಕೆ1234567 read", Kind.METER_NO, "ಕೆ1234567"),  # starts with a Kannada letter
        ("Plot No. ௧௩-J.", Kind.PLOT_NO, "௧௩-J"),
        (
            "residing at No. 14, Kamarajar Street, Chennai - ६०००४२ and nothing else here",
            Kind.ADDRESS,
            "No. 14, Kamarajar Street, Chennai - ६०००४२",
        ),
    ],
)
def test_context_reads_letters_and_digits_of_any_script(text, kind, value):
    assert (kind, value) in values(ContextDetector(), text)


def test_a_pin_code_that_starts_with_a_zero_of_any_script_is_not_one():
    text = "residing at 5 Gandhi Road, Erode 012345, Salem ०१२३४५, Chennai - ६०००४२ and more"
    found = [t for k, t in values(ContextDetector(), text) if k is Kind.ADDRESS]
    assert found == ["5 Gandhi Road, Erode 012345, Salem ०१२३४५, Chennai - ६०००४२"]


def test_a_cell_ending_in_a_pin_code_of_any_script_is_an_address():
    row = "a\tNo. 95/8, Punnagai Street, Madurai - ६२५१०६\tb\n"
    assert [t for k, t in values(ContextDetector(), row) if k is Kind.ADDRESS] == [
        "No. 95/8, Punnagai Street, Madurai - ६२५१०६"
    ]


def test_context_finds_exactly_the_value_in_the_brief():
    hidden = [t for _, t in values(ContextDetector(), "Consumer No: 6049318275")]
    assert hidden == ["6049318275"]


@pytest.mark.parametrize(
    "text",
    [
        "North by : Land belonging to the temple",  # no name, only a lower-case word
        "North by : Vacant land left for a park",  # not a name: "land" is lower case
        # The full stop of "No." is not the end of a line: a plot number follows it.
        "NORTH BY -        Plot No. 31-H belonging to the temple",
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


SIDE_BY_SIDE = (
    " Circle                                COIMBATORE         Address           NO. 111/2, NEYTHAL NAGAR MAIN\n"
    " Distribution                          COIMBATORE                              ROAD, ANNUR, COIMBATORE -\n"
    "                                                                                                    641653\n"
    " Service Connection Number           00-871-649-9456\n"
)


def test_an_address_in_a_box_beside_another_is_found_line_by_line():
    """The lines of the address are separate lines of the page, with the other box's words
    between them. Each line of the address is hidden, and not the other box's words."""
    found = [t for k, t in values(ContextDetector(), SIDE_BY_SIDE) if k is Kind.ADDRESS]
    assert found == ["NO. 111/2, NEYTHAL NAGAR MAIN", "ROAD, ANNUR, COIMBATORE -"]


def test_a_line_under_a_label_that_is_not_at_the_same_left_edge_is_not_part_of_the_address():
    text = (
        "Section        MANACHANALLUR     Address         NO. 5, GANDHI ROAD,\n"
        "Circle         SALEM             Billing cycle                       Bi-Monthly\n"
    )
    found = [t for k, t in values(ContextDetector(), text) if k is Kind.ADDRESS]
    assert found == ["NO. 5, GANDHI ROAD,"]


def test_a_word_ending_in_address_is_not_a_label():
    text = "Email Address   someone\n                 SALEM - 636455\n"
    assert not [t for k, t in values(ContextDetector(), text) if k is Kind.ADDRESS]


def test_a_cell_of_a_spreadsheet_row_that_ends_in_a_pin_code_is_an_address():
    row = "Thenmozhi\t6485 4864 0262\tNo. 95/8, Punnagai Street, Melur, Madurai - 625106\tnote\n"
    found = [t for k, t in values(ContextDetector(), row) if k is Kind.ADDRESS]
    assert found == ["No. 95/8, Punnagai Street, Melur, Madurai - 625106"]


def test_a_line_with_no_tab_is_not_taken_for_a_cell():
    line = "the house, the road, Salem - 636455\n"
    assert not [t for k, t in values(ContextDetector(), line) if k is Kind.ADDRESS]


def test_an_address_without_a_pin_code_ends_at_a_stop_word_or_the_end_of_the_paragraph():
    text = "residing at 5 Gandhi Road, Erode, hereinafter called\n\nresiding at 7 Nehru Road, Salem"
    assert [t for _, t in values(ContextDetector(), text)] == [
        "5 Gandhi Road, Erode",
        "7 Nehru Road, Salem",
    ]


def test_context_words_come_from_the_language_file_not_from_the_code():
    english = get_language("en")
    assert "s/o" in english.name_triggers and "residing at" in english.address_triggers
    assert "address" in english.address_labels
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
    # One digit, or a name too short to be one, would match far too much.
    assert values(KnownValues([(Kind.NUMBER, "5"), (Kind.PERSON, "Raj")]), "5 and 55 and Raj") == []


def test_a_short_number_the_rules_read_is_hidden_wherever_it_is_printed():
    """A plot number such as 13-J is a private field of a deed. Four letters and digits is too
    strict a minimum for it, so a value with a digit needs only three."""
    text = "Plot No. 13-J and later plot 13-J again, not 113-J or 13-Jx; survey 45/2."
    known = [(Kind.PLOT_NO, "13-J"), (Kind.SURVEY_NO, "45/2")]
    assert values(KnownValues(known), text) == [
        (Kind.PLOT_NO, "13-J"),
        (Kind.PLOT_NO, "13-J"),
        (Kind.SURVEY_NO, "45/2"),
    ]


def test_a_short_value_with_no_digit_is_still_not_looked_for():
    assert values(KnownValues([(Kind.PLACE, "Ooty"), (Kind.PLACE, "Goa")]), "Goa and Ooty") == [
        (Kind.PLACE, "Ooty")
    ]


@pytest.mark.parametrize(
    "text,kind,value",
    [
        ("Plot No. 13-J, comprised in", Kind.PLOT_NO, "13-J"),
        ("situated in Survey No. 45/2 of the village", Kind.SURVEY_NO, "45/2"),
        ("Survey Number: 9063/5A, Salem", Kind.SURVEY_NO, "9063/5A"),
        ("bearing plot number 218-M.", Kind.PLOT_NO, "218-M"),
    ],
)
def test_context_finds_a_survey_or_plot_number_by_its_label(text, kind, value):
    assert (kind, value) in values(ContextDetector(), text)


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


# ---- Chitragupta: names and addresses ----


class FakePipe:
    """Writes down what it is asked and answers from a list, one answer for each piece."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def __call__(self, text):
        self.asked.append(text)
        return self.answers.pop(0) if self.answers else []


def group(start, end, label, score=0.99):
    return {"start": start, "end": end, "entity_group": label, "score": score, "word": "ignored"}


def test_chitragupta_gets_pieces_with_no_line_breaks():
    pipe = FakePipe()
    text = "sold to Bapurao\nGaikwad on\r\nthe west"
    ChitraguptaNames(pipe).find(text, "en")
    [sent] = pipe.asked
    assert "\n" not in sent and "\r" not in sent and len(sent) == len(text)


# Every tag the model can give, and the kind it is hidden as.
CHITRAGUPTA_TAGS = {
    "PERSON": Kind.PERSON,
    "ADDRESS": Kind.ADDRESS,
    "PINCODE": Kind.PINCODE,
    "PHONE": Kind.PHONE,
    "EMAIL": Kind.EMAIL,
    "AADHAAR": Kind.AADHAAR,
    "PAN": Kind.PAN,
    "GSTIN": Kind.GSTIN,
    "IFSC": Kind.IFSC,
    "BANK_ACCOUNT": Kind.NUMBER,
    "CARD_NUMBER": Kind.NUMBER,
    "DOB": Kind.NUMBER,
    "VOTER_ID": Kind.CODE,
    "PASSPORT": Kind.CODE,
    "DRIVING_LICENCE": Kind.CODE,
    "VEHICLE_REG": Kind.CODE,
    "UPI_ID": Kind.CODE,
    "IP_ADDRESS": Kind.CODE,
}


def test_chitragupta_keeps_every_tag_it_can_give_because_we_hide_whatever_any_layer_finds():
    text = "a" * 800 + " Murugan Selvaraj, No. 5, Salem - 636455 call 9876543210 " + "b" * 800
    pipe = FakePipe(
        [],
        [
            group(1, 17, "PERSON", 0.97),
            group(19, 40, "ADDRESS"),
            group(34, 40, "PINCODE"),
            group(46, 56, "PHONE"),
        ],
    )
    found = ChitraguptaNames(pipe).find(text, "en")
    assert [(f.kind, text[f.start : f.end]) for f in found] == [
        (Kind.PERSON, "Murugan Selvaraj"),
        (Kind.ADDRESS, "No. 5, Salem - 636455"),
        (Kind.PINCODE, "636455"),
        (Kind.PHONE, "9876543210"),
    ]
    assert all(f.layer is Source.local_model for f in found)
    assert found[0].score == pytest.approx(0.97)


@pytest.mark.parametrize("tag,kind", sorted(CHITRAGUPTA_TAGS.items()))
def test_each_chitragupta_tag_is_hidden_as_its_kind(tag, kind):
    text = "xx 4111 1111 1111 1111 yy"
    [found] = ChitraguptaNames(FakePipe([group(3, 22, tag)])).find(text, "en")
    assert (found.kind, text[found.start : found.end]) == (kind, "4111 1111 1111 1111")


def test_a_tag_nobody_listed_is_still_hidden_as_a_code():
    """A model that gains a tag must not make its findings vanish."""
    text = "xx NEWTHING12 yy"
    [found] = ChitraguptaNames(FakePipe([group(3, 13, "SOMETHING_NEW")])).find(text, "en")
    assert found.kind is Kind.CODE


def test_chitragupta_has_the_name_layer_rank():
    assert ChitraguptaNames(FakePipe()).rank is Rank.NAME


# ---- A piece longer than a model can read is cut again, never silently left unread ----


def test_a_piece_that_does_not_fit_is_cut_in_two_that_overlap_and_cover_all_of_it():
    from padpp.privacy.detectors.gliner_names import split_to_fit

    text = " ".join(f"w{n:03d}" for n in range(200))  # 200 words
    parts = split_to_fit(100, text, lambda piece: len(piece.split()) <= 30)
    assert all(len(piece.split()) <= 30 for _, piece in parts)
    assert all(text[start - 100 : start - 100 + len(piece)] == piece for start, piece in parts)
    covered = set()
    for start, piece in parts:
        covered |= set(range(start - 100, start - 100 + len(piece)))
    assert covered == set(range(len(text)))
    # Two neighbours share a stretch, so that a name cut at the edge of one is whole in the other.
    assert all(
        a_end > b_start
        for (a_start, a), (b_start, _) in itertools.pairwise(parts)
        for a_end in [a_start + len(a)]
    )


def test_a_piece_that_fits_is_left_whole_and_a_single_word_is_never_cut_forever():
    from padpp.privacy.detectors.gliner_names import split_to_fit

    assert split_to_fit(0, "short text", lambda piece: True) == [(0, "short text")]
    assert split_to_fit(0, "x" * 50, lambda piece: False)  # ends, though nothing ever fits


@pytest.mark.parametrize("piece", [" x", "a b", " ab", "ab", "a  b c", "   ", "x" * 30])
def test_a_piece_that_never_fits_ends_and_loses_none_of_its_text(piece):
    """Whatever the piece, the cutting makes progress: it cannot recurse for ever."""
    from padpp.privacy.detectors.gliner_names import split_to_fit

    parts = split_to_fit(7, piece, lambda part: False)
    covered = set()
    for start, part in parts:
        assert piece[start - 7 : start - 7 + len(part)] == part
        covered |= set(range(start - 7, start - 7 + len(part)))
    assert covered == set(range(len(piece)))


class CountingPipe(FakePipe):
    """Reads at most `limit` words of a piece, as a model with a token limit does: the rest is
    never seen, and it says so only by what it does not find."""

    def __init__(self, limit, *answers):
        super().__init__(*answers)
        self.limit = limit
        self.tokenizer = lambda piece: {"input_ids": piece.split()}

    def __call__(self, text):
        self.asked.append(text)
        seen = " ".join(text.split()[: self.limit])
        return (
            [group(text.index("Murugan"), text.index("Murugan") + 7, "PERSON")]
            if "Murugan" in seen
            else []
        )


def test_chitragupta_is_never_given_a_piece_over_its_token_limit():
    """The model drops what is past 512 tokens without a word. A dense piece is cut again."""
    text = " ".join(["0l"] * 400) + " Murugan Selvaraj"  # 1,200 characters of short words
    pipe = CountingPipe(limit=50)
    found = ChitraguptaNames(pipe, limit=50).find(text, "en")
    assert all(len(piece.split()) <= 50 for piece in pipe.asked)
    assert [text[f.start : f.end] for f in found] == ["Murugan"]


def test_chitragupta_without_a_limit_shows_the_loss_this_guards_against():
    text = " ".join(["0l"] * 400) + " Murugan Selvaraj"
    assert ChitraguptaNames(CountingPipe(limit=50), limit=None).find(text, "en") == []


class WordLimitModel:
    class config:
        max_len = 40

    def __init__(self):
        self.asked = []

    def predict_entities(self, text, labels, threshold):
        self.asked.append(text)
        seen = text.split()[: self.config.max_len]
        return (
            [
                {
                    "start": text.index("Murugan"),
                    "end": text.index("Murugan") + 7,
                    "label": "name",
                    "score": 0.9,
                    "text": "x",
                }
            ]
            if "Murugan" in seen
            else []
        )


def test_gliner_is_never_given_more_words_than_its_limit():
    text = " ".join(["0l"] * 300) + " Murugan Selvaraj"
    model = WordLimitModel()
    found = GlinerNames(model).find(text, "en")
    assert all(len(piece.split()) <= 40 for piece in model.asked)
    assert [text[f.start : f.end] for f in found] == ["Murugan"]


# ---- The real models ----


def test_the_real_gliner_finds_a_name_and_an_address(gliner):
    text = "Paid by Murugan Selvaraj, residing at No. 14, Kamarajar Street, Velachery, Chennai"
    found = GlinerNames(gliner).find(text, "en")
    assert Kind.PERSON in {f.kind for f in found}
    assert "Murugan Selvaraj" in [text[f.start : f.end] for f in found]
    assert any(f.kind is Kind.ADDRESS and "Kamarajar" in text[f.start : f.end] for f in found)


def test_the_real_chitragupta_finds_a_name_and_an_address(chitragupta):
    text = "Paid by Murugan Selvaraj, residing at No. 14, Kamarajar Street, Velachery, Chennai"
    found = ChitraguptaNames(chitragupta).find(text, "en")
    assert "Murugan Selvaraj" in [text[f.start : f.end] for f in found if f.kind is Kind.PERSON]
    assert any(f.kind is Kind.ADDRESS and "Kamarajar" in text[f.start : f.end] for f in found)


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


@pytest.mark.parametrize(
    "loader", ["gliner_names.load_gliner", "chitragupta_names.load_chitragupta"]
)
def test_each_model_loads_with_no_network_and_an_empty_cache(models, tmp_path, loader):
    """A loader may fetch the tokenizer or settings of the model it was built on. Here the cache
    is empty and the library is offline, so a fetch would fail. It is a new process, because the
    libraries read their offline setting when they are first imported."""
    module, function = loader.split(".")
    script = (
        "from pathlib import Path\n"
        f"from padpp.privacy.detectors.{module} import {function}\n"
        f"{function}(Path({str(models)!r}))\n"
        "print('loaded')\n"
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
        timeout=900,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip().endswith("loaded")
    cache = tmp_path / "empty-cache"
    assert not cache.exists() or not any(cache.rglob("*"))


def test_loading_the_finder_prints_only_json_lines(models, tmp_path):
    """OBS-1: every line the service writes is JSON. Loading a model draws a progress bar, and
    torch prints a note about redirects. Neither holds text, and neither is JSON."""
    import json

    script = (
        "from pathlib import Path\n"
        "from padpp.logs import setup\n"
        "setup()\n"
        "from padpp.privacy.finder import build_finder\n"
        f"finder = build_finder(Path({str(models)!r}))\n"
        "finder.find('Paid by Murugan Selvaraj, residing at No. 14, Kamarajar Street, Chennai')\n"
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
        timeout=900,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout == ""
    for line in done.stderr.splitlines():
        json.loads(line)  # a progress bar or a note is not JSON, and fails here


@pytest.mark.parametrize(
    "first",
    [
        "padpp.privacy.detectors.presidio_engine",
        "padpp.privacy.finder",
        "padpp.privacy.detectors.gliner_names",
        "padpp.privacy.detectors.chitragupta_names",
    ],
)
def test_importing_any_privacy_module_first_prints_nothing_that_is_not_json(first, tmp_path):
    """OBS-1. torch notes that "Redirects are not supported" when it is first imported, and the
    silencing used to depend on which of our modules was imported first."""
    import json

    done = subprocess.run(
        [sys.executable, "-c", f"import {first}"],
        check=False,
        # The code under test is the one on PYTHONPATH when there is one (a copy of the repo).
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(tmp_path),
            "VIRTUAL_ENV": "",
            "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
        },
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stderr[-1500:]
    assert done.stdout == ""
    for line in done.stderr.splitlines():
        json.loads(line)


# A deed's price is private, and so are the duty and fee worked out from it. When the deed's
# rules miss them, the context layer still hides them, so they never reach an LLM.
@pytest.mark.parametrize(
    "text,hidden",
    [
        ("Stamp Duty Rs. 1,61,140/-   Registration Fee Rs. 46,040/-", ["1,61,140", "46,040"]),
        (
            (
                "for a total sale consideration of Rs.\n 23,02,000/- (Rupees Twenty Three Lakh Two\n"
                " Thousand Only) paid"
            ),
            ["23,02,000", "Twenty Three Lakh Two\n Thousand"],
        ),
        ("Sale consideration: ₹ 5,69,000", ["5,69,000"]),
    ],
)
def test_a_deed_s_price_duty_and_fee_are_found(text, hidden):
    found = [t for k, t in values(ContextDetector(), text) if k is Kind.AMOUNT]
    assert found == hidden


def test_an_amount_with_no_price_label_is_left_alone():
    text = "Net amount payable Rs. 1,250.00 by 12-06-2026"
    assert not [f for f in values(ContextDetector(), text) if f[0] is Kind.AMOUNT]


def test_a_name_wrapped_onto_the_next_line_of_its_cell_is_found_whole():
    text = (
        " SOUTH BY -        Land belonging to Thiru. Murugan\n"
        "                   Selvaraj\n"
        " EAST BY -         23 feet wide road\n"
    )
    names = [t for k, t in values(ContextDetector(), text) if k is Kind.PERSON]
    # "belonging to" and the title "Thiru" both lead to it, so it may be found twice.
    assert set(names) == {"Murugan\n                   Selvaraj"}


def test_a_line_of_other_words_after_a_name_is_not_taken_as_its_end():
    text = "belonging to Thiru. Murugan\n EAST BY - 23 feet wide road\n"
    names = [t for k, t in values(ContextDetector(), text) if k is Kind.PERSON]
    assert set(names) == {"Murugan"}


# ---- An area of land is found by its unit ----
# A deed's extent was found only by the deed's rules. With the rules off (LEAK-1) it reached
# the LLM: "a total extent of 2,400 sq. ft.", "measuring in all 6 Acres 3 Guntas".


@pytest.mark.parametrize(
    "text,value",
    [
        ("to a total extent of 2,400 sq. ft.\nbounded on the north", "2,400 sq. ft."),
        ('marked "A" above, measuring 1,200 Sq.Ft. and bounded', "1,200 Sq.Ft."),
        ("and measuring in all 6 Acres 3 Guntas Schedule B", "6 Acres 3 Guntas"),
        ("an extent of 2-10 acres in Survey No. 45/2", "2-10 acres"),
        ("about 0.25 hectare of dry land", "0.25 hectare"),
        ("a site of 40 x 60 square feet", "60 square feet"),
        ("measuring 150 sq. mtrs, more or less", "150 sq. mtrs"),
        ("an extent of 12 cents", "12 cents"),
    ],
)
def test_context_finds_an_area_by_its_unit(text, value):
    assert (Kind.EXTENT, value) in values(ContextDetector(), text)


@pytest.mark.parametrize(
    "text",
    [
        "Units consumed 104 kWh",
        "Survey No. 45 in the village",
        "Acres of land were sold",
        "Rs. 1,200",
    ],
)
def test_a_number_with_no_area_unit_or_a_unit_with_no_number_is_not_an_area(text):
    assert Kind.EXTENT not in [kind for kind, _ in values(ContextDetector(), text)]
