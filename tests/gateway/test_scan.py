"""The last check before a prompt leaves: it looks at the finished prompt for anything personal.

Each part of the scan has a leak below that only that part catches, so removing any one part
fails a test.
"""

import pytest

from padpp.gateway.scan import id_shape_hits, scan_prompt
from padpp.models import Kind
from tests.gateway.conftest import clean_text

NAME = {"<PERSON_1>": (Kind.PERSON, "Murugan Selvaraj")}


def reasons(prompt: str, text) -> set[str]:
    return {hit.reason for hit in scan_prompt(prompt, text)}


def test_scan_allows_tokens_dates_and_bill_amounts():
    assert (
        scan_prompt(
            "<PERSON_1> owes 1,905.60 by 15-11-2026", clean_text(allowed={"190560", "15112026"})
        )
        == []
    )


@pytest.mark.parametrize(
    "leak,originals,spellings,reason",
    [
        # The whole value, with its case, spaces and punctuation changed.
        ("ab 12 c", {"<CONSUMER_NO_1>": (Kind.CONSUMER_NO, "AB-12/C")}, None, "original"),
        # Another way the same value was printed in the document.
        (
            "Tumkur",
            {"<PLACE_1>": (Kind.PLACE, "Tumakuru")},
            {"<PLACE_1>": ("Tumakuru", "TUMKUR")},
            "original",
        ),
        # A part of a name, on its own.
        ("Selvaraj", NAME, None, "name_part"),
        # The street of an address, without its number or town.
        (
            "GANDHI  ROAD",
            {"<ADDRESS_1>": (Kind.ADDRESS, "12, Gandhi Road, Jayanagar, Bengaluru")},
            None,
            "address_part",
        ),
        # A PAN with spaces in it, which the detectors' pattern does not allow.
        ("ABCDE 1234 F", NAME, None, "id_shape"),
        # Eight digits that nobody explained.
        ("88123456", NAME, None, "long_number"),
    ],
)
def test_each_part_of_the_scan_catches_what_only_it_can(leak, originals, spellings, reason):
    text = clean_text("Owner <TOKEN_1>", originals, spellings=spellings)
    assert reasons(f"Instructions. Owner <TOKEN_1> {leak}.", text) == {reason}


@pytest.mark.parametrize(
    "leak", ["murugan  SELVARAJ", "M-U-R-U-G-A-N", "selvaraj.", "Selva raj", "MURUGAN\nSELVARAJ"]
)
def test_a_name_is_found_whatever_its_case_spacing_or_punctuation(leak):
    assert scan_prompt(f"Owner {leak}", clean_text(originals=NAME))


@pytest.mark.parametrize("prompt", ["The premises are let.", "Kumaraswamy signs."])
def test_a_name_part_inside_a_longer_word_is_not_a_hit(prompt):
    text = clean_text(originals={"<PERSON_1>": (Kind.PERSON, "Prem Kumar")})
    assert scan_prompt(prompt, text) == []


def test_a_name_part_under_four_letters_is_not_looked_for():
    # "Raj" alone would match far too much. The whole name is still looked for.
    text = clean_text(originals={"<PERSON_1>": (Kind.PERSON, "Raj Selvaraj")})
    assert scan_prompt("Raj Bhavan, Bengaluru", text) == []
    assert scan_prompt("raj selvaraj", text)


def test_a_long_value_is_found_even_inside_other_words():
    text = clean_text(originals={"<CONSUMER_NO_1>": (Kind.CONSUMER_NO, "ZZ8379812")})
    assert reasons("Ref:ZZ-83798-12X", text) >= {"original"}


@pytest.mark.parametrize(
    "shape,kind",
    [
        ("4821 7736 1094", Kind.AADHAAR),
        ("4821-7736-1O94", Kind.AADHAAR),  # O for 0, as OCR reads it
        ("4821.7736.1094", Kind.AADHAAR),
        ("482177361094", Kind.AADHAAR),
        ("ABCDE1234F", Kind.PAN),
        ("abcde 1234 f", Kind.PAN),
        ("ABCDE 1O34 F", Kind.PAN),
        ("ABCDE 1OSB F", None),  # three letters for digits is too many to call it a PAN
        ("29ABCDE1234F1Z5", Kind.PAN),  # a GSTIN holds a PAN
        ("A B C D E 1 2 3 4 F", Kind.PAN),  # one to a box, as on a form
        ("a-b-c-d-e-1-o-3-4-f", Kind.PAN),
        ("ABCDE 1 2 3 4 F", Kind.PAN),  # some groups whole, some one to a box
        ("A B C D E 1234 F", Kind.PAN),
        ("A\tB\tC\tD\tE\t1\t2\t3\t4\tF", Kind.PAN),  # a form's boxes read as tabs
        ("A    B    C    D    E    1    2    3    4    F", Kind.PAN),  # or as wide gaps
        ("A B C D E 1 O S B F", None),
        ("98765 43210", Kind.PHONE),
        ("+91 98765-43210", Kind.PHONE),
        ("9876S43210", Kind.PHONE),  # S for 5
        ("SBIN0001234", Kind.IFSC),
        ("SBINO001234", Kind.IFSC),
        ("someone@example.com", Kind.EMAIL),
    ],
)
def test_id_shapes_are_found_loosely(shape, kind):
    found = {hit.kind for hit in id_shape_hits(f"Ref {shape} here")}
    assert found == ({kind} if kind else set())


@pytest.mark.parametrize(
    "words",
    [
        "CORPORATION",
        "Total 1,905.60 Rs",
        "Billing period 17-05-2026 to 17-06-2026",
        "No: RD/45/QWER/2026",
        "Units 104 kWh at Rs 5.80",
        "Bills of 2026",
        "XXXX-XXXX-1094",
        "<PERSON_1> and <AADHAAR_2>",
        "Grade A B C D E, rows 1 2 3 4",  # single letters and digits, but not a PAN in order
        "I am a b c 1234 x",
    ],
)
def test_ordinary_words_and_numbers_are_not_id_shapes(words):
    assert id_shape_hits(words) == []


def test_public_text_gets_only_the_id_shape_check():
    # A public notice has no hidden values, and its reference numbers are meant to be there.
    public = clean_text("Notice 88123456", {}, confirmed_public=True)
    assert scan_prompt("Notice 88123456", public) == []
    hits = scan_prompt("Notice 4821-7736-1O94", public)
    assert [(hit.reason, hit.kind) for hit in hits] == [("id_shape", Kind.AADHAAR)]


def test_a_long_number_is_found_with_separators_and_inside_a_code():
    text = clean_text(originals={})
    for number in ("8812-3456", "88,12,34,56", "A/c 881 234 567", "ZZ88123456"):
        assert reasons(f"Pay {number}", text) == {"long_number"}, number


def test_an_allowed_number_is_found_when_joined_to_another():
    text = clean_text(originals={}, allowed={"190560"})
    assert reasons("Pay 1,905.60", text) == set()
    assert reasons("Pay 1,905.60/2026", text) == {"long_number"}


def test_digits_of_any_script_are_read_as_digits():
    # An Aadhaar in Devanagari digits is an ID shape, and an amount the rules read is allowed
    # however its digits are written.
    public = clean_text("x", {}, confirmed_public=True)
    hits = scan_prompt(
        "Aadhaar \u096a\u096e\u0968\u0967 \u096d\u096d\u0969\u096c \u0967\u0966\u096f\u096a", public
    )
    assert [(hit.reason, hit.kind) for hit in hits] == [("id_shape", Kind.AADHAAR)]
    amount = "\u0967,\u096f\u0966\u096b.\u096c\u0966"  # 1,905.60
    assert reasons(f"Pay {amount}", clean_text(originals={}, allowed={"190560"})) == set()
    assert reasons(f"Pay {amount}", clean_text(originals={})) == {"long_number"}


def test_a_hit_holds_no_value():
    hits = scan_prompt("Murugan Selvaraj ABCDE1234F 88123456", clean_text(originals=NAME))
    assert hits
    for hit in hits:
        shown = repr(hit) + str(hit)
        assert not any(
            word in shown.casefold() for word in ("murugan", "selvaraj", "abcde", "8812")
        )


def test_a_town_in_a_short_piece_of_address_is_not_a_street():
    # The finder can give part of an address on its own, the town and district. A bill prints
    # the town again as the name of its section office, which is not a leak.
    text = clean_text(originals={"<ADDRESS_1>": (Kind.ADDRESS, "PERUNDURAI, ERODE - 638052")})
    assert scan_prompt("Section  PERUNDURAI   Name <ADDRESS_1>", text) == []


@pytest.mark.parametrize("number", ["3120 - 4550", "3120 – 4550", "3120-4550", "3120_4550"])
def test_a_long_number_in_groups_joined_by_a_dash_is_one_number(number):
    assert reasons(f"Pay {number} here", clean_text(originals={})) == {"long_number"}


@pytest.mark.parametrize(
    "address",
    [
        "NO 5 GANDHI ROAD, PERUNDURAI, ERODE - 638052",  # three parts: the last two are places
        "NO 5 GANDHI ROAD, PERUNDURAI",  # two parts, the first with a door number
    ],
)
def test_the_street_of_a_short_address_is_still_found(address):
    text = clean_text(originals={"<ADDRESS_1>": (Kind.ADDRESS, address)})
    assert reasons("Delivered at No 5 Gandhi Road today", text) == {"address_part"}
