import json
from pathlib import Path

import openpyxl
import pypdfium2
import pytest

from padpp.languages import get_language
from padpp.models import Finding, Kind, Source
from padpp.values.ids import find_ids, verhoeff_valid

ROOT = Path(__file__).resolve().parents[2]


def kinds(text, **options):
    return [(f.kind, text[f.start : f.end]) for f in find_ids(text, **options)]


def test_verhoeff():
    assert verhoeff_valid("2363") and not verhoeff_valid("2364")  # published example


@pytest.mark.parametrize("digits", ["", "23 63", "236a", "௨௩௬௩"])
def test_verhoeff_wants_plain_digits(digits):
    assert not verhoeff_valid(digits)


def test_a_wrong_checksum_is_still_found_with_a_lower_score():
    bad = find_ids("Aadhaar No. 4821 7736 1094")[0]
    assert bad.kind == Kind.AADHAAR and 0 < bad.score < 1
    assert bad.layer == Source.deterministic


def test_a_right_checksum_scores_higher():
    # 2363 is valid; build a valid 12-digit number by appending the check digit.
    stem = "48217736109"
    check = next(d for d in "0123456789" if verhoeff_valid(stem + d))
    good = find_ids(f"Aadhaar {stem + check}")[0]
    bad = find_ids("Aadhaar 482177361094")[0]
    assert verhoeff_valid(stem + check) and good.score > bad.score


def test_a_finding_is_frozen():
    finding = find_ids("PAN ABCDE1234F")[0]
    assert isinstance(finding, Finding)
    with pytest.raises(AttributeError):
        finding.start = 0


@pytest.mark.parametrize(
    "text,want",
    [
        ("AadhaarNo.4821-7736-1094", (Kind.AADHAAR, "4821-7736-1094")),
        (
            "Aadhaar 4821 77B6 1O94",
            (Kind.AADHAAR, "4821 77B6 1O94"),
        ),  # misread digits, label present
        ("PAN ABCDE1234F", (Kind.PAN, "ABCDE1234F")),
        ("GSTIN 33ABCDE1234F1Z5", (Kind.GSTIN, "33ABCDE1234F1Z5")),
        ("IFSC ZZZZ0001234", (Kind.IFSC, "ZZZZ0001234")),
        ("Ph: +91 90000 00012", (Kind.PHONE, "+91 90000 00012")),
        ("Salem - 636455", (Kind.PINCODE, "636455")),
    ],
)
def test_finds(text, want):
    assert kinds(text) == [want]


@pytest.mark.parametrize(
    "text,want",
    [
        # Aadhaar
        ("Aadhaar No. 482177361094", (Kind.AADHAAR, "482177361094")),
        ("Aadhaar ४८२१ ७७३६ १०९४", (Kind.AADHAAR, "४८२१ ७७३६ १०९४")),  # Devanagari digits
        ("ஆதார் Aadhaar ௪௮௨௧-௭௭௩௬-௧௦௯௪", (Kind.AADHAAR, "௪௮௨௧-௭௭௩௬-௧௦௯௪")),  # Tamil digits
        ("Aadhaar: 4821 7736 1094.", (Kind.AADHAAR, "4821 7736 1094")),
        ("UID 4821 7736 1094", (Kind.AADHAAR, "4821 7736 1094")),
        # PAN
        ("holding PAN OSHDG8235O and", (Kind.PAN, "OSHDG8235O")),  # fourth letter D is not real
        ("(AEGDL9474K)", (Kind.PAN, "AEGDL9474K")),
        # GSTIN
        ("29WWCDT0558Z1ZP", (Kind.GSTIN, "29WWCDT0558Z1ZP")),
        # IFSC
        ("IFSC: ZZZZ0936508.", (Kind.IFSC, "ZZZZ0936508")),
        ("SBIN0001234", (Kind.IFSC, "SBIN0001234")),
        # Phone
        ("90000 00072", (Kind.PHONE, "90000 00072")),
        ("9000000074", (Kind.PHONE, "9000000074")),
        ("Mobile 09000000074", (Kind.PHONE, "09000000074")),
        ("Call 91-90000-00012 now", (Kind.PHONE, "91-90000-00012")),
        ("+91-9000 000 012", (Kind.PHONE, "+91-9000 000 012")),
        ("Ph ९०००० ०००१२", (Kind.PHONE, "९०००० ०००१२")),
        # Email
        ("mail thenmozhi.ilango@example.com.", (Kind.EMAIL, "thenmozhi.ilango@example.com")),
        ("<v.b.sawant@mail.example.co.in>", (Kind.EMAIL, "v.b.sawant@mail.example.co.in")),
        # PIN code
        ("Madurai -\n625106, holding PAN", (Kind.PINCODE, "625106")),
        ("BENGALURU - 560066", (Kind.PINCODE, "560066")),
        ("Salem-636455", (Kind.PINCODE, "636455")),
        ("PIN 636455", (Kind.PINCODE, "636455")),
        ("Pincode: 636455", (Kind.PINCODE, "636455")),
        ("PIN Code - 636455", (Kind.PINCODE, "636455")),
        ("Annur, Coimbatore, 641653.", (Kind.PINCODE, "641653")),
        ("Annur, Coimbatore, 641653\nNext line", (Kind.PINCODE, "641653")),
        ("Salem - ६३६४५५", (Kind.PINCODE, "६३६४५५")),
    ],
)
def test_finds_more_shapes(text, want):
    assert kinds(text) == [want]


def test_several_ids_in_one_text_come_back_in_order():
    text = "PAN ABCDE1234F, Aadhaar 4821 7736 1094, Salem - 636455"
    assert [k for k, _ in kinds(text)] == [Kind.PAN, Kind.AADHAAR, Kind.PINCODE]


def test_a_gstin_hides_its_pan_inside_it():
    # Only the GSTIN is reported, never the PAN that is part of it.
    assert kinds("33ODXDU0327H1ZO") == [(Kind.GSTIN, "33ODXDU0327H1ZO")]


def test_twelve_digits_that_start_91_are_reported_as_both():
    # A phone with the country code and an Aadhaar look the same. Hide it as either.
    found = {kind for kind, _ in kinds("Call 919000000012")}
    assert found == {Kind.PHONE, Kind.AADHAAR}


def test_a_bare_twelve_digit_number_scores_below_a_grouped_one():
    bare = find_ids("Ref 482177361094")[0]
    grouped = find_ids("Ref 4821 7736 1094")[0]
    assert bare.kind == grouped.kind == Kind.AADHAAR and 0 < bare.score < grouped.score


def test_the_fourth_letter_of_a_pan_never_decides():
    real = find_ids("ABCPE1234F")[0]  # P is a real PAN letter
    fake = find_ids("ABCDE1234F")[0]  # D is not
    assert real.kind == fake.kind == Kind.PAN
    assert 0 < fake.score <= real.score <= 1


@pytest.mark.parametrize(
    "text",
    [
        "Card 4111 1111 1111 1111",
        "Rs. 45,75,000",
        "01-10-2026 to 31-10-2026",
        "Document No. 3187/2026",
        "Units 245 Reading 12845",
        "LT-1 Domestic",
        "Consumer No 00-454-006-2222",
        "Consumer No 004540062222",  # 12 digits, like an Aadhaar
    ],
)
def test_lookalikes_are_not_aadhaar_pan_or_phone(text):
    assert not {k for k, _ in kinds(text)} & {Kind.AADHAAR, Kind.PAN, Kind.PHONE}


@pytest.mark.parametrize(
    "text",
    [
        "L0074471178961193",  # an invoice number, with a phone and an Aadhaar inside it
        "ZB93450000200432",
        "x4821 7736 1094",
        "4821 7736 1094x",
        "ABCDE1234FG",
        "XABCDE1234F",
        "9000000012345",  # 13 digits
        "x9000000012",
        "9000000012x",
        "00-805-218-8622",
        "4821 7736 1094 5566",  # a longer chain of groups, like a card number
        "Aadhaar 4821 7736 109",  # too short
        "Aadhaar 1821 7736 1094",  # an Aadhaar never starts with 1
        "Aadhaar 0821 7736 1094",
        "Ph 5000000012",  # mobile numbers start 6 to 9
        "@example.com",
    ],
)
def test_nothing_inside_a_longer_run_is_an_id(text):
    assert kinds(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Reading 636455",
        "Bill No 636455",
        "Rs. 636455",
        "Total 123456.50",
        "Amount - 123456.50",
        "Salem - 036455",  # a PIN code never starts with 0
        "Salem - 6364555",
        "Meter 12 - 636455 units",  # a digit before the dash, not a place name
        "Units 245 Reading 12845",
    ],
)
def test_a_bare_six_digit_number_is_not_a_pin_code(text):
    assert Kind.PINCODE not in {k for k, _ in kinds(text)}


def test_letters_count_as_digits_only_after_the_label():
    assert kinds("Aadhaar 4821 77B6 1O94") == [(Kind.AADHAAR, "4821 77B6 1O94")]
    assert kinds("Ref 4821 77B6 1O94") == []
    # The label must be within 20 characters before the number.
    assert kinds("Aadhaar " + "x" * 20 + " 4821 77B6 1O94") == []


@pytest.mark.parametrize(
    "text",
    [
        "Amt 482177361094.50",
        "Rs 9876543210.00",
        "Rs 9876543210.5",
        "Total 1.9876543210",
        "Aadhaar 4821 7736 1094.50",
    ],
)
def test_a_number_with_decimals_is_an_amount_not_an_id(text):
    assert kinds(text) == []


def test_a_full_stop_that_ends_a_sentence_is_not_a_decimal_point():
    assert kinds("Call 9876543210. Then wait") == [(Kind.PHONE, "9876543210")]
    assert kinds("Aadhaar 4821 7736 1094.") == [(Kind.AADHAAR, "4821 7736 1094")]


@pytest.mark.parametrize(
    "text,want",
    [
        ("PAN abcde1234f", (Kind.PAN, "abcde1234f")),
        ("PAN Abcde1234F", (Kind.PAN, "Abcde1234F")),
        ("33abcde1234f1z5", (Kind.GSTIN, "33abcde1234f1z5")),
        ("GSTIN 33ABCDE1234F1z5", (Kind.GSTIN, "33ABCDE1234F1z5")),
        ("IFSC code: sbin0001234", (Kind.IFSC, "sbin0001234")),
        ("ifsc Sbin0001234.", (Kind.IFSC, "Sbin0001234")),
    ],
)
def test_ids_in_lower_case_are_found(text, want):
    assert kinds(text) == [want]


@pytest.mark.parametrize(
    "upper,lower,label",
    [
        ("ABCPE1234F", "abcpe1234f", "PAN"),
        ("33ABCDE1234F1Z5", "33abcde1234f1z5", "GSTIN"),
        ("SBIN0001234", "sbin0001234", "IFSC"),
    ],
)
def test_lower_case_scores_lower_unless_a_label_is_just_before(upper, lower, label):
    assert find_ids(upper)[0].score > find_ids(lower)[0].score > 0
    assert find_ids(f"{label} {lower}")[0].score == find_ids(f"{label} {upper}")[0].score


def test_lower_case_ids_do_not_swallow_ordinary_words():
    assert kinds("the abcde1234fg and xabcde1234f and sbin00012345") == []


def test_the_letters_of_other_alphabets_are_not_pan_letters():
    # "K" is the Kelvin sign and "ſ" a long s: a case-blind pattern would take them for K and s.
    assert kinds("PAN ABCDE1234\u212a") == []
    assert kinds("sbin0001\u017f34") == []


@pytest.mark.parametrize(
    "text,want",
    [
        ("Aadhaar 4821 77361094", "4821 77361094"),
        ("Aadhaar 48217736 1094", "48217736 1094"),
        ("Aadhaar 4821 7736\n1094", "4821 7736\n1094"),
        ("Aadhaar 4821 7736-1094", "4821 7736-1094"),
        ("Aadhaar No 4821  7736  1094", "4821  7736  1094"),
        ("Aadhaar 4821/7736/1094", "4821/7736/1094"),
        ("Aadhaar 4821-7736 1094", "4821-7736 1094"),
        ("Aadhaar 4821 7736\r\n1094", "4821 7736\r\n1094"),
        ("Aadhaar 48 21 77 36 10 94", "48 21 77 36 10 94"),
        ("Aadhaar 4821 77B6\n1O94", "4821 77B6\n1O94"),
        # The same number with its usual 4-4-4 grouping needs no label.
        ("4821 7736\n1094", "4821 7736\n1094"),
        ("4821  7736  1094", "4821  7736  1094"),
        ("4821/7736/1094", "4821/7736/1094"),
        ("4821 7736-1094", "4821 7736-1094"),
    ],
)
def test_an_aadhaar_with_uneven_spacing_is_found(text, want):
    assert kinds(text) == [(Kind.AADHAAR, want)]


@pytest.mark.parametrize(
    "text",
    [
        "Ref 4821 77361094",  # not 4-4-4 and no label
        "Ref 48217736 1094",
        "Ref 4821 7736 10 94",
        "Ref 48 21 77 36 10 94",
        "17-05-2026 - 17-06-2026",  # a billing period holds 12 digits in 4 groups
        "No. 2026 / 17 / 06 / 2026",
        "4821 7736\n1094 5566",  # a longer chain
        "Aadhaar 4821 7736 109",  # still too short
        "Aadhaar 4821 7736 10945",  # and too long
    ],
)
def test_other_groupings_need_the_label(text):
    assert Kind.AADHAAR not in {k for k, _ in kinds(text)}


def test_a_tab_between_cells_does_not_join_them():
    assert kinds("4821\t7736\t1094") == []


def test_a_label_word_inside_another_word_is_not_a_label():
    # "uid" sits inside "guide", and "pin" inside "spin".
    assert kinds("guide 4821 77B6 1O94") == []
    assert Kind.PINCODE not in {k for k, _ in kinds("spin 636455")}


def test_misread_letters_lower_the_score():
    # Same number, once printed right and once with two digits misread as letters.
    stem = "48217736109"
    check = next(d for d in "0123456789" if verhoeff_valid(stem + d))
    number = stem + check
    clean = find_ids(f"Aadhaar {number}")[0]
    misread = find_ids("Aadhaar " + number.replace("0", "O", 1).replace("8", "B", 1))[0]
    assert misread.score < clean.score


@pytest.mark.parametrize(
    "text",
    [
        "Chennai, Tamil Nadu 600001",
        "Chennai, Tamil Nadu, 600001",
        "Chennai Tamilnadu 600001.",
        "Bengaluru, KARNATAKA 560066",
        "Port Blair, Andaman and Nicobar Islands 744101",
        "Tamil\nNadu 600001",
    ],
)
def test_a_pin_code_after_a_state_name_needs_no_dash(text):
    assert [k for k, _ in kinds(text)] == [Kind.PINCODE]


@pytest.mark.parametrize(
    "text",
    [
        "Karnataka Power 560066",
        "Karnataka 56006",
        "Karnataka 5600667",
        "Tamil Nadu 060001",
        "Tamil Nadu Electricity Board 600001",
    ],
)
def test_a_state_name_alone_does_not_make_a_pin_code(text):
    assert Kind.PINCODE not in {k for k, _ in kinds(text)}


def test_the_state_names_come_from_the_language_file(tmp_path):
    (tmp_path / "xx.yaml").write_text("number_words: {}\nmonths: {}\nstates: [Lalland]\n")
    other = get_language("xx", folder=tmp_path)
    assert kinds("Lalland 600001", language=other) == [(Kind.PINCODE, "600001")]
    assert kinds("Tamil Nadu 600001", language=other) == []


def test_the_label_words_come_from_the_language_file(tmp_path):
    (tmp_path / "xx.yaml").write_text(
        "number_words: {}\nmonths: {}\nid_words: {aadhaar: [jumla], pincode: [kode]}\n"
    )
    other = get_language("xx", folder=tmp_path)
    assert kinds("Jumla 4821 77B6 1O94", language=other) == [(Kind.AADHAAR, "4821 77B6 1O94")]
    assert kinds("Aadhaar 4821 77B6 1O94", language=other) == []
    assert kinds("kode 636455", language=other) == [(Kind.PINCODE, "636455")]
    assert kinds("PIN 636455", language=other) == []


# ---- the fake documents: everything listed as personal must be found ----

ID_KINDS = ["AADHAAR", "PAN", "GSTIN", "IFSC", "PHONE", "EMAIL", "PINCODE"]
SAMPLES = ROOT / "samples"


def pdf_text(path):
    pdf = pypdfium2.PdfDocument(path)
    try:
        return "\n".join(page.get_textpage().get_text_range() for page in pdf)
    finally:
        pdf.close()


def sheet_text(path):
    book = openpyxl.load_workbook(path, read_only=True)
    try:
        rows = (row for sheet in book for row in sheet.iter_rows(values_only=True))
        return "\n".join("\t".join("" if c is None else str(c) for c in row) for row in rows)
    finally:
        book.close()


def digital_samples():
    for truth in sorted(SAMPLES.glob("*.truth.json")):
        stem = truth.name.removesuffix(".truth.json")
        if (SAMPLES / f"{stem}.xlsx").exists():
            text = sheet_text(SAMPLES / f"{stem}.xlsx")
        else:
            text = pdf_text(SAMPLES / f"{stem}.pdf")
        if len(text.strip()) > 200:  # a scan has no text layer: nothing to read here
            yield stem, text, json.loads(truth.read_text())


SAMPLE_LIST = list(digital_samples())


@pytest.mark.parametrize("stem,text,truth", SAMPLE_LIST, ids=[row[0] for row in SAMPLE_LIST])
def test_every_listed_id_in_a_digital_sample_is_found(stem, text, truth):
    found = {(f.kind.value, text[f.start : f.end]) for f in find_ids(text)}
    wanted = {(kind, value) for kind, value in truth["pii"] if kind in ID_KINDS}
    assert wanted <= found, sorted(wanted - found)


@pytest.mark.parametrize("stem,text,truth", SAMPLE_LIST, ids=[row[0] for row in SAMPLE_LIST])
def test_only_the_boards_own_ids_are_flagged_among_the_lookalikes(stem, text, truth):
    # The board's GSTIN and bank code look like IDs and are hidden too: harmless, and a
    # detector that cannot tell them from a person's is safer hiding both. Nothing else may be.
    flagged = [
        f.kind
        for f in find_ids(text)
        for lookalike in truth["lookalikes"]
        if text[f.start : f.end] == lookalike
    ]
    assert set(flagged) <= {Kind.GSTIN, Kind.IFSC}


@pytest.mark.parametrize("sep", ["–", "‐", "­", "\u200b", "−"])
def test_an_aadhaar_with_a_unicode_or_invisible_separator_is_found_whole(sep):
    number = f"4821{sep}7736{sep}1094"
    assert kinds(f"Aadhaar {number} issued") == [(Kind.AADHAAR, number)]


def test_a_phone_with_an_en_dash_is_found():
    assert kinds("Mobile 98450–12345.") == [(Kind.PHONE, "98450–12345")]
