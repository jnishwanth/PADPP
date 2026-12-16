"""Crafted layouts, each built from words with `build_page`, as a reader would give them.

The generator makes two layouts and the rules read both perfectly, which proves little. A real
bill will lay things out another way. Each case here must give the right value or None. A wrong
value at high confidence is the one outcome that is never acceptable, because the checks may
agree with it and nothing asks an LLM.
"""

from datetime import date
from decimal import Decimal

import pytest

from padpp.doctypes import HANDLERS
from padpp.models import DocType, RawDocument
from padpp.readers.base import PageWords, RawWord
from padpp.readers.layout import build_page

EB = HANDLERS[DocType.EB_BILL]
CHAR, HEIGHT = 5.0, 9.0


def doc(*rows, pitch: float = 12.0, height: float = HEIGHT) -> RawDocument:
    """A page from rows. A row is a list of (x, text); the text may hold several words.
    A row may also be (position, cells), to put it between two others."""
    words = []
    for number, row in enumerate(rows):
        position, cells = (
            row if isinstance(row[0], int | float) and isinstance(row[1], list) else (number, row)
        )
        top = 100 + position * pitch
        for x, text in cells:
            for part in text.split(" "):
                words.append(RawWord(part, (x, top, x + CHAR * len(part), top + height), 1.0))
                x += CHAR * (len(part) + 1)
    return RawDocument([build_page(PageWords(600, 800, words), 1, False)])


def read(*rows, **layout) -> dict:
    return {name: field.value for name, field in EB.extract(doc(*rows, **layout)).items()}


# ---- 1. A dash used as the separator ----


def test_a_dash_between_label_and_value_is_not_part_of_the_value():
    got = read([(50, "Consumer No"), (200, "- 6049318275")])
    assert got["consumer_number"] == "6049318275"


@pytest.mark.parametrize("dash", ["-", "–", "—", "=", ":"])
def test_a_standalone_separator_is_dropped_before_text_and_amounts(dash):
    got = read(
        [(50, "Consumer No"), (200, f"{dash} 6049318275")],
        [(50, "Fixed Charges"), (200, f"{dash} 300.00")],
        [(50, "Energy Charges"), (200, f"{dash}   551.00")],
    )
    assert got["consumer_number"] == "6049318275"
    assert got["fixed_charges"] == Decimal("300.00")
    assert got["energy_charges"] == Decimal("551.00")


def test_a_dash_after_the_label_does_not_flip_the_sign_of_a_charge():
    got = read([(50, "Fixed Charges - 300.00")], [(50, "Energy Charges - 551.00")])
    assert got["fixed_charges"] == Decimal("300.00")
    assert got["energy_charges"] == Decimal("551.00")


def test_a_minus_glued_to_its_digits_is_kept():
    got = read([(50, "GoK subsidy"), (250, "-1,020.89")], [(50, "Subsidy"), (250, "-5.00")])
    assert got["subsidy"] == Decimal("-5.00")


def test_a_colon_glued_or_spaced_is_dropped():
    for text in ("Due Date:15-11-2026", "Due Date : 15-11-2026", "Due Date: 15-11-2026"):
        assert read([(50, text)])["due_date"] == date(2026, 11, 15)


# ---- 2. A heading next to a heading is not a value ----


def test_a_row_of_headings_over_a_row_of_values_gives_each_its_own_value():
    got = read(
        [(50, "Consumer No."), (150, "Consumer Name"), (300, "Bill Date"), (400, "Due Date")],
        [(50, "6049318275"), (150, "ASHA RAO"), (300, "18-06-2026"), (400, "03-07-2026")],
    )
    assert got["consumer_number"] == "6049318275"
    assert got["consumer_name"] == "ASHA RAO"
    assert got["bill_date"] == date(2026, 6, 18)
    assert got["due_date"] == date(2026, 7, 3)


def test_a_heading_with_no_value_under_it_gives_none_not_the_next_heading():
    got = read([(50, "Consumer Name"), (200, "Bill Date")], [(200, "18-06-2026")])
    assert got["consumer_name"] is None
    assert got["bill_date"] == date(2026, 6, 18)


def test_the_headings_of_a_board_are_known_too(copy_boards):
    from padpp.doctypes.eb_bill import EbBill

    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo Vidyut"],
                "labels": {"consumer_name": ["Grahak Naam"], "tariff_category": ["Dar Shreni"]},
            }
        }
    )
    handler = EbBill(boards)
    page = doc(
        [(50, "Demo Vidyut")],
        [(50, "Grahak Naam"), (200, "Dar Shreni")],
        [(200, "LT-1")],
    )
    got = {n: f.value for n, f in handler.extract(page).items()}
    assert got["consumer_name"] is None
    assert got["tariff_category"] == "LT-1"


# ---- 3. Rows with a quantity and a rate before the amount ----


def test_a_charge_with_quantity_and_rate_columns_takes_the_amount_at_the_end():
    got = read(
        [(50, "Fixed Charges"), (200, "2"), (260, "150"), (330, "300.00")],
        [(50, "Energy Charges"), (200, "104"), (260, "5.80"), (330, "603.20")],
        [(50, "Tax"), (330, "81.29")],
    )
    assert got["fixed_charges"] == Decimal("300.00")
    assert got["energy_charges"] == Decimal("603.20")
    assert got["taxes"] == Decimal("81.29")


def test_a_unit_word_between_the_quantity_and_the_amount_does_not_stop_the_search():
    got = read([(50, "Energy Charges"), (200, "104 kWh"), (280, "5.80"), (350, "603.20")])
    assert got["energy_charges"] == Decimal("603.20")


def test_a_box_beside_the_charge_is_not_part_of_its_row():
    got = read(
        [
            (50, "Energy charges (HSN 2716)"),
            (230, "2,152.90"),
            (330, "Balance as of 01-04-2026"),
            (480, "3,200.00"),
        ],
        [(50, "Fixed charges"), (230, "0.00"), (330, "Interest credited"), (480, "184.32")],
    )
    assert got["energy_charges"] == Decimal("2152.90")
    assert got["fixed_charges"] == Decimal("0.00")


# ---- 4. A block that runs into the rows below it ----

BESCOM = (50, "Bangalore Electricity Supply Company")
HEAD = (50, "Name & Address:")


def test_the_address_stops_at_a_row_that_starts_with_a_label():
    got = read(
        [BESCOM],
        [HEAD],
        [(50, "ASHA RAO")],
        [(50, "12 MG ROAD, BENGALURU - 560001")],
        [(50, "Tariff"), (250, "LT-1")],
        [(50, "Due Date"), (250, "03-07-2026")],
    )
    assert got["consumer_name"] == "ASHA RAO"
    assert got["service_address"] == "12 MG ROAD, BENGALURU - 560001"


def test_labels_set_close_beside_the_address_are_not_part_of_it():
    got = read(
        [BESCOM],
        [HEAD],
        [(50, "ASHA RAO")],
        [(50, "12 MG ROAD, BENGALURU - 560001 Tariff Due Date 03-07-2026")],
    )
    assert got["service_address"] == "12 MG ROAD, BENGALURU - 560001"


def test_a_row_below_with_a_label_inside_a_cell_ends_the_address_there():
    got = read(
        [BESCOM],
        [HEAD],
        [(50, "ASHA RAO")],
        [(50, "FLAT 4, GREEN APARTMENTS")],
        [(50, "BENGALURU - 560001 Tariff Due Date 03-07-2026")],
    )
    assert got["service_address"] == "FLAT 4, GREEN APARTMENTS BENGALURU - 560001"


def test_if_the_name_line_is_missing_the_first_address_line_is_not_the_name():
    got = read(
        [BESCOM],
        [HEAD],
        [(50, "12 MG ROAD,")],
        [(50, "WHITEFIELD")],
    )
    assert got["consumer_name"] is None
    assert got["service_address"] == "12 MG ROAD, WHITEFIELD"


def test_a_name_with_no_address_under_it_gives_the_name_and_no_address():
    got = read([BESCOM], [HEAD], [(50, "ASHA RAO")], [(50, "Tariff"), (250, "LT-1")])
    assert got["consumer_name"] == "ASHA RAO" and got["service_address"] is None


# ---- 5. An address that is cut short must say so ----

LABELLED_ADDRESS = [
    [(50, "Consumer Name"), (250, "ASHA RAO")],
    [(50, "Service Address"), (250, "FLAT 4, GREEN APARTMENTS,")],
    [(250, "12 MG ROAD,")],
    [(250, "BENGALURU - 560001")],
]
WHOLE = "FLAT 4, GREEN APARTMENTS, 12 MG ROAD, BENGALURU - 560001"


@pytest.mark.parametrize("pitch", [11.0, 12.0, 14.0, 16.0, 20.0])
def test_an_address_joins_whatever_the_line_pitch(pitch):
    assert read(*LABELLED_ADDRESS, pitch=pitch)["service_address"] == WHOLE


@pytest.mark.parametrize("pitch", [11.0, 12.0, 14.0, 16.0])
def test_a_stacked_address_joins_whatever_the_line_pitch(pitch):
    got = read(
        [BESCOM],
        [HEAD],
        [(50, "ASHA RAO")],
        [(50, "FLAT 4, GREEN APARTMENTS,")],
        [(50, "BENGALURU - 560001")],
        (6, [(50, "Meter Readings for Meter ID ZZ1")]),  # after a blank line
        pitch=pitch,
    )
    assert got["service_address"] == "FLAT 4, GREEN APARTMENTS, BENGALURU - 560001"


def test_the_next_row_of_values_is_not_joined_even_when_it_is_close():
    got = read(
        [(50, "Service Address"), (250, "FLAT 4, GREEN APARTMENTS, BENGALURU - 560001")],
        [(50, "Billing Period Start"), (250, "17-05-2026")],
        pitch=14.0,
        height=11.0,
    )
    assert got["service_address"] == "FLAT 4, GREEN APARTMENTS, BENGALURU - 560001"


def test_a_page_with_no_word_boxes_gives_the_first_line_but_asks_for_a_look():
    from tests.doctypes.conftest import text_page

    text = "Service Address     FLAT 4, GREEN APARTMENTS,\n                    BENGALURU - 560001"
    field = EB.extract(RawDocument([text_page(text)]))["service_address"]
    assert field.value == "FLAT 4, GREEN APARTMENTS,"
    assert field.needs_review and field.confidence < 0.75


def test_a_page_with_boxes_does_not_ask_for_a_look():
    field = EB.extract(doc(*LABELLED_ADDRESS))["service_address"]
    assert field.value == WHOLE and not field.needs_review and field.confidence == 0.95


# ---- Small ones ----


def test_a_unit_word_after_a_number_is_not_in_the_way():
    got = read(
        [(50, "Units Consumed"), (250, "104 kWh")],
        [(50, "Previous Reading"), (250, "3,088 kWh")],
    )
    assert got["units_consumed"] == 104 and got["previous_reading"] == 3088


@pytest.mark.parametrize("text", ["300.00 Rs", "300.00 Rs.", "Rs. 300.00", "₹300.00", "300.00/-"])
def test_a_currency_mark_before_or_after_an_amount_is_fine(text):
    assert read([(50, "Fixed Charges"), (250, text)])["fixed_charges"] == Decimal("300.00")


def test_total_amount_before_tax_is_not_the_total():
    got = read([(50, "Total Amount Before Tax"), (300, "1,000.00")])
    assert got["total_amount"] is None


# ---- 7. Variations the review found safe: they must stay safe ----


def right_or_none(got, field, *right):
    assert got[field] is None or got[field] in right, f"{field} read as {got[field]!r}"


@pytest.mark.parametrize(
    "label",
    ["consumer no", "CONSUMER NO", "Consumer No.", "ConsumerNo.", "Consumer  No", "Consumer No:"],
)
def test_the_label_may_vary_in_case_dots_and_spaces(label):
    assert read([(50, label), (250, "6049318275")])["consumer_number"] == "6049318275"


def test_a_label_glued_to_its_value():
    assert read([(50, "ConsumerNo.6049318275")])["consumer_number"] == "6049318275"
    assert read([(50, "Consumer No:6049318275")])["consumer_number"] == "6049318275"


@pytest.mark.parametrize(
    "printed",
    ["15-11-2026", "15/11/2026", "15.11.2026", "15 Nov 2026", "15-Nov-2026", "15 November 2026"],
)
def test_dates_in_the_ways_they_are_printed(printed):
    assert read([(50, "Due Date"), (250, printed)])["due_date"] == date(2026, 11, 15)


@pytest.mark.parametrize(
    "printed",
    ["1,234.50", "Rs. 1,234.50", "Rs 1,234.50", "₹1,234.50", "₹ 1,234.50", "1234.50", "1,234.50/-"],
)
def test_amounts_in_the_ways_they_are_printed(printed):
    assert read([(50, "Net Payable Amount"), (350, printed)])["total_amount"] == Decimal("1234.50")


def test_an_indian_grouped_amount():
    assert read([(50, "Net Payable Amount"), (350, "Rs. 12,34,567.00")])["total_amount"] == Decimal(
        "1234567.00"
    )


@pytest.mark.parametrize("lines", [1, 2, 4])
def test_an_address_of_one_two_or_four_lines(lines):
    parts = ["FLAT 4, GREEN APARTMENTS,", "12 MG ROAD,", "WHITEFIELD,", "BENGALURU - 560001"]
    parts = parts[: lines - 1] + parts[-1:] if lines < 4 else parts
    rows = [[(50, "Service Address"), (250, parts[0])], *([(250, p)] for p in parts[1:])]
    assert read(*rows)["service_address"] == " ".join(parts)


def test_a_stacked_address_of_one_and_of_four_lines():
    for parts in (
        ["BENGALURU - 560001"],
        ["FLAT 4,", "12 MG ROAD,", "WHITEFIELD,", "BENGALURU - 560001"],
    ):
        got = read([BESCOM], [HEAD], [(50, "ASHA RAO")], *([(50, p)] for p in parts))
        assert got["service_address"] == " ".join(parts) and got["consumer_name"] == "ASHA RAO"


def test_the_value_below_its_label():
    got = read(
        [(50, "Consumer No"), (250, "Due Date")],
        [(50, "6049318275"), (250, "15-11-2026")],
    )
    assert got["consumer_number"] == "6049318275" and got["due_date"] == date(2026, 11, 15)


def test_a_value_under_a_different_column_is_not_taken():
    got = read([(50, "Consumer No"), (400, "Due Date")], [(250, "6049318275"), (400, "15-11-2026")])
    assert got["consumer_number"] is None
    assert got["due_date"] == date(2026, 11, 15)


def test_credit_and_debit_marks_never_give_a_wrong_sign():
    # 300.00 Cr is money owed to the customer. It is read as that, or not read.
    right_or_none(read([(50, "Arrears"), (250, "300.00 Dr")]), "arrears", Decimal("300.00"))
    right_or_none(read([(50, "Arrears"), (250, "300.00 Cr")]), "arrears", Decimal("-300.00"))
    right_or_none(read([(50, "Arrears"), (250, "300.00 CR")]), "arrears", Decimal("-300.00"))
    assert read([(50, "Arrears"), (250, "300.00 Cr")])["arrears"] != Decimal("300.00")


def test_text_that_is_not_a_value_gives_none_never_a_guess():
    got = read(
        [(50, "Consumer No"), (250, "N/A")],
        [(50, "Due Date"), (250, "on receipt")],
        [(50, "Net Payable Amount"), (350, "see below")],
        [(50, "Units Consumed"), (250, "--")],
    )
    assert (
        got["consumer_number"],
        got["due_date"],
        got["total_amount"],
        got["units_consumed"],
    ) == (
        None,
        None,
        None,
        None,
    )


def test_an_empty_page_gives_nothing():
    assert set(read([(50, "Thank you")]).values()) == {None}


# ---- Round 2: when a rule is unsure it says so, below the line where the LLM is asked ----

ASK_LLM = 0.6


def settled(field, *right) -> None:
    """The field is right, empty, or flagged: needs_review and below ASK_LLM, so an LLM is asked.
    A wrong value at ASK_LLM or above is the one thing that must never happen."""
    if field.value is None or field.value in right:
        return
    assert field.needs_review and field.confidence < ASK_LLM, (
        f"{field.value!r} at {field.confidence}"
    )


def extract(*rows, **layout) -> dict:
    return EB.extract(doc(*rows, **layout))


def stacked(*lines, name="ASHA RAO", tail=()):
    return extract([BESCOM], [HEAD], [(50, name)], *([(50, line)] for line in lines), *tail)


# ---- R1. A stop or a cut that shortens a block is flagged ----


@pytest.mark.parametrize(
    "second",
    [
        "Tax Colony, Phase 2",
        "Units Layout",
        "Tariff Road",
        "Name Plate Street",
        "Consumption Rd, Mysuru",
        "Pay By Road, Hubballi",
    ],
)
def test_an_address_line_that_only_starts_with_a_label_word_is_still_the_address(second):
    got = stacked("FLAT 4, GREEN APARTMENTS,", second)
    assert got["service_address"].value == f"FLAT 4, GREEN APARTMENTS, {second}"
    assert not got["service_address"].needs_review


def test_a_label_word_in_the_middle_of_a_line_is_not_a_cut():
    got = stacked("12 Tariff Road, Mysuru")
    assert got["service_address"].value == "12 Tariff Road, Mysuru"
    assert not got["service_address"].needs_review


@pytest.mark.parametrize(
    "stopper",
    [
        [(50, "Tariff"), (250, "LT-1")],
        [(50, "Tariff: LT-1")],
        [(50, "Tariff LT-1")],
        [(50, "Due Date"), (250, "03-07-2026")],
        [(50, "Tariff Due Date 03-07-2026")],
    ],
)
def test_a_block_that_a_label_row_cuts_short_is_flagged(stopper):
    got = extract(
        [BESCOM], [HEAD], [(50, "ASHA RAO")], [(50, "FLAT 4, GREEN APARTMENTS,")], stopper
    )
    settled(got["service_address"], "FLAT 4, GREEN APARTMENTS,")
    assert got["service_address"].needs_review


def test_a_label_cut_in_the_middle_of_a_line_is_flagged():
    got = stacked("12 MG ROAD, BENGALURU - 560001 Tariff Due Date 03-07-2026")
    assert got["service_address"].value == "12 MG ROAD, BENGALURU - 560001"
    assert got["service_address"].needs_review and got["service_address"].confidence < ASK_LLM


def test_the_same_line_address_is_flagged_when_a_label_cuts_it():
    got = extract(
        [
            (50, "Service Address"),
            (250, "12 MG ROAD, BENGALURU - 560001 Tariff Due Date 03-07-2026"),
        ]
    )
    settled(got["service_address"], "12 MG ROAD, BENGALURU - 560001")
    assert got["service_address"].needs_review


def test_a_block_that_ends_by_distance_is_not_flagged():
    got = stacked("FLAT 4, GREEN APARTMENTS,", "BENGALURU - 560001", tail=[(6, [(50, "Tariff")])])
    assert got["service_address"].value == "FLAT 4, GREEN APARTMENTS, BENGALURU - 560001"
    assert not got["service_address"].needs_review


# ---- R2. A block longer than usual, or running into a row of label and value ----

ADDRESS = "FLAT 4, GREEN APARTMENTS, BENGALURU - 560001"
# An address whose last line has no PIN code, so only the rules for what follows it can end it.
NO_PIN = "FLAT 4, GREEN APARTMENTS, BENGALURU,"


@pytest.mark.parametrize(
    "row",
    [
        [(50, "Sanctioned Load (kW)"), (250, "2.00")],
        [(50, "Meter ID"), (250, "ZZ123")],
        [(50, "GSTIN"), (250, "29ABCDE1234F1Z5")],
        [(50, "RR No."), (250, "ZZ83798")],
        [(50, "Bill No."), (250, "0006659527")],
        [(50, "Phone"), (250, "9000000001")],
    ],
)
def test_a_tight_row_of_label_and_value_below_the_address_is_not_the_address(row):
    got = extract(
        [BESCOM],
        [HEAD],
        [(50, "ASHA RAO")],
        [(50, "FLAT 4, GREEN APARTMENTS,")],
        [(50, "BENGALURU,")],
        row,
    )
    settled(got["service_address"], NO_PIN)
    assert got["service_address"].value == NO_PIN and got["service_address"].needs_review


def test_an_address_line_with_another_column_beside_it_is_still_joined():
    # BESCOM prints "Sanctioned Load (kW) 2.00" in the next column, on the address's own row.
    got = extract(
        [BESCOM],
        [HEAD],
        [(50, "ASHA RAO"), (300, "Type"), (400, "Domestic")],
        [(50, "FLAT 4, GREEN APARTMENTS,"), (300, "Tariff"), (400, "LT-1")],
        [(50, "BENGALURU - 560001"), (300, "Sanctioned Load (kW)"), (440, "2.00")],
    )
    assert got["service_address"].value == ADDRESS and not got["service_address"].needs_review


def test_a_block_over_the_line_limit_keeps_its_first_lines_and_is_flagged():
    lines = [f"LINE {n}," for n in range(1, 8)]
    got = stacked(*lines)
    assert got["service_address"].value == "LINE 1, LINE 2, LINE 3, LINE 4,"
    assert got["service_address"].needs_review and got["service_address"].confidence < ASK_LLM


def test_a_block_of_exactly_the_limit_is_not_flagged():
    got = stacked("LINE 1,", "LINE 2,", "LINE 3,", "LINE 4,")
    assert got["service_address"].value == "LINE 1, LINE 2, LINE 3, LINE 4,"
    assert not got["service_address"].needs_review


def test_a_same_line_address_is_limited_too():
    rows = [
        [(50, "Service Address"), (250, "LINE 1,")],
        *([(250, f"LINE {n},")] for n in range(2, 8)),
    ]
    got = extract(*rows)
    assert got["service_address"].value == "LINE 1, LINE 2, LINE 3, LINE 4,"
    assert got["service_address"].needs_review


def test_a_board_file_sets_its_own_line_limit(copy_boards):
    from padpp.doctypes.eb_bill import EbBill

    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo Vidyut"],
                "name_and_address": ["Pata"],
                "max_address_lines": 2,
            }
        }
    )
    page = doc(
        [(50, "Demo Vidyut")],
        [(50, "Pata")],
        [(50, "ASHA RAO")],
        *([(50, f"LINE {n},")] for n in range(1, 5)),
    )
    got = EbBill(boards).extract(page)
    assert got["service_address"].value == "LINE 1, LINE 2,"
    assert got["service_address"].needs_review


@pytest.mark.parametrize("limit", [0, -1, "four", 2.5, True])
def test_a_wrong_line_limit_in_a_board_file_is_refused(limit, copy_boards):
    from padpp.doctypes.eb_bill import EbBill

    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo"],
                "max_address_lines": limit,
            }
        }
    )
    with pytest.raises(ValueError):
        EbBill(boards)


# ---- R3. A heading beside a label, or its value ----


@pytest.mark.parametrize(
    ("heading", "under"),
    [("Phone No", "9000000001"), ("Billing Cycle", "Bi-Monthly"), ("Mobile", "9000000001")],
)
def test_an_unknown_heading_beside_the_name_label_is_not_the_name(heading, under):
    got = extract(
        [(50, "Consumer Name"), (250, heading)],
        [(50, "ASHA RAO"), (250, under)],
    )
    settled(got["consumer_name"], "ASHA RAO")
    assert got["consumer_name"].value != heading or got["consumer_name"].needs_review


def test_the_name_under_its_heading_is_found_when_the_heading_beside_it_is_known():
    got = extract(
        [(50, "Consumer Name"), (250, "Bill Date")],
        [(50, "ASHA RAO"), (250, "18-06-2026")],
    )
    assert got["consumer_name"].value == "ASHA RAO" and not got["consumer_name"].needs_review


def test_labels_and_values_in_two_columns_are_not_flagged_when_the_next_label_is_known():
    got = extract(
        [(50, "Consumer Name"), (250, "ASHA RAO")],
        [(50, "Due Date"), (250, "03-07-2026")],
    )
    assert got["consumer_name"].value == "ASHA RAO" and not got["consumer_name"].needs_review


def test_the_same_two_columns_with_a_label_we_do_not_know_are_flagged_not_guessed():
    # "Phone No" under the label looks like a value, and "9000000001" under the name looks like
    # one too. Headings over values would look just the same, so a rule cannot tell. It says so.
    got = extract(
        [(50, "Consumer Name"), (250, "ASHA RAO")],
        [(50, "Phone No"), (250, "9000000001")],
    )
    settled(got["consumer_name"], "ASHA RAO")
    assert got["consumer_name"].needs_review


def test_a_name_with_nothing_below_it_is_not_flagged():
    got = extract([(50, "Consumer Name"), (250, "ASHA RAO")])
    assert got["consumer_name"].value == "ASHA RAO" and not got["consumer_name"].needs_review


# ---- R4. Two amounts on one row ----


def test_two_amounts_with_nothing_to_say_which_is_the_charge_are_flagged():
    # Current and previous period, say. 280.00 is not the charge, or not obviously.
    got = extract([(50, "Fixed Charges"), (250, "300.00"), (320, "280.00")])
    settled(got["fixed_charges"], Decimal("300.00"))
    assert got["fixed_charges"].needs_review


@pytest.mark.parametrize(
    "cells",
    [
        [(250, "2"), (300, "150"), (370, "300.00")],
        [(250, "104"), (300, "@"), (320, "5.80"), (370, "603.20")],
        [(250, "104"), (300, "at"), (320, "5.80"), (370, "603.20")],
        [(250, "104 kWh"), (330, "5.80"), (370, "603.20")],
        [(250, "104"), (290, "kWh"), (330, "5.80"), (380, "603.20")],
        [(250, "104"), (300, "5.80/kWh"), (370, "603.20")],
    ],
)
def test_a_quantity_and_a_rate_before_the_amount_are_not_a_second_amount(cells):
    got = extract([(50, "Energy Charges"), *cells])
    assert got["energy_charges"].value in (Decimal("300.00"), Decimal("603.20"))
    assert not got["energy_charges"].needs_review


def test_a_quantity_with_a_rate_that_has_no_mark_is_flagged_not_trusted():
    got = extract([(50, "Energy Charges"), (250, "104"), (300, "5.80"), (370, "603.20")])
    settled(got["energy_charges"], Decimal("603.20"))


def test_an_integer_then_a_dash_then_an_amount_is_flagged_not_read_as_the_integer():
    # "104" is a quantity, the dash ends the run, and the amount comes last. The rule cannot be
    # sure the dash is not a column break, so it asks.
    got = extract([(50, "Energy Charges"), (250, "104"), (300, "—"), (400, "603.20")])
    settled(got["energy_charges"], Decimal("603.20"))
    assert got["energy_charges"].value != Decimal(104) or got["energy_charges"].needs_review


def test_a_box_beside_the_row_is_still_not_part_of_it():
    got = extract(
        [
            (50, "Energy charges (HSN 2716)"),
            (230, "2,152.90"),
            (330, "Balance as of 01-04-2026"),
            (480, "3,200.00"),
        ]
    )
    assert got["energy_charges"].value == Decimal("2152.90")
    assert not got["energy_charges"].needs_review


def test_a_whole_rupee_amount_with_nothing_after_it_is_fine():
    got = extract([(50, "Net Payable Amount"), (350, "1113")])
    assert got["total_amount"].value == Decimal(1113) and not got["total_amount"].needs_review


# ---- R5. A known limit: a minus with a space after it ----


def test_a_spaced_minus_is_read_as_a_separator_and_the_total_check_flags_the_bill():
    """KNOWN LIMIT, recorded on purpose. "- 250.00" is a separator and 250.00, because boards
    print "Label - value" (item 1 of round 1). A bill that really prints a credit as "- 250.00"
    loses its sign. It is not silent: with any other charge on the bill, the total no longer
    adds up, so total_mismatch lowers the fields below ASK_LLM and an LLM is asked."""
    from padpp.confidence import after_checks

    fields = EB.extract(
        doc(
            [(50, "Energy Charges"), (350, "100.00")],
            [(50, "Net Payable Amount"), (350, "- 250.00")],
        )
    )
    assert fields["total_amount"].value == Decimal("250.00")
    issues = EB.check(fields)
    assert [i.code for i in issues] == ["total_mismatch"]
    lowered = after_checks(fields, issues)
    assert lowered["total_amount"].confidence < ASK_LLM and lowered["total_amount"].needs_review
    assert lowered["energy_charges"].confidence < ASK_LLM


def test_a_minus_glued_to_its_digits_keeps_its_sign():
    got = extract([(50, "Net Payable Amount"), (350, "-250.00")])
    assert got["total_amount"].value == Decimal("-250.00")


# ---- Round 3 ----
# ---- C1. A heading beside the label, with nothing under it ----


def test_a_heading_with_nothing_under_it_is_not_trusted_because_it_is_alone():
    # "Remarks" is no label, so the layout is unclear (it was "Category" until that became one).
    got = extract([(50, "Consumer Name"), (250, "Remarks")], [(50, "RAVI KUMAR")])
    settled(got["consumer_name"], "RAVI KUMAR")
    assert got["consumer_name"].value != "Category" or got["consumer_name"].needs_review


def test_the_cell_under_the_label_is_preferred_to_one_with_nothing_under_it():
    # "Remarks" is no label, so the layout is unclear (it was "Category" until that became one).
    got = extract([(50, "Consumer Name"), (250, "Remarks")], [(50, "RAVI KUMAR")])
    assert got["consumer_name"].value == "RAVI KUMAR" and got["consumer_name"].needs_review


def test_a_number_under_the_label_is_no_name_so_the_cell_beside_it_stays_unflagged():
    got = extract([(50, "Consumer Name"), (250, "RAVI KUMAR")], [(50, "9000000001")])
    assert got["consumer_name"].value == "RAVI KUMAR" and not got["consumer_name"].needs_review


# ---- C2. A list of "Label: value" is not a heading row ----


@pytest.mark.parametrize(
    "rows",
    [
        [[(50, "Consumer Name: RAVI KUMAR")], [(50, "Service Address: 12 MG ROAD,")]],
        [[(50, "Consumer Name : RAVI KUMAR")], [(50, "Service Address : 12 MG ROAD,")]],
        [[(50, "Consumer Name: RAVI KUMAR")], [(50, "Due Date: 03-07-2026")]],
    ],
)
def test_a_colon_list_gives_the_name_without_a_flag(rows):
    got = extract(*rows)
    assert got["consumer_name"].value == "RAVI KUMAR"
    assert not got["consumer_name"].needs_review and got["consumer_name"].confidence == 0.95


def test_a_colon_list_still_flags_when_the_next_cell_is_not_a_label():
    got = extract([(50, "Consumer Name: RAVI KUMAR")], [(50, "Remarks: 9000000001")])
    settled(got["consumer_name"], "RAVI KUMAR")


# ---- C3. Short rows of something else under a stacked address ----

TWO_LINES = ([(50, "FLAT 4, GREEN APARTMENTS,")], [(50, "BENGALURU - 560001")])


@pytest.mark.parametrize(
    "row",
    [
        [(50, "Phase"), (250, "Single")],
        [(50, "Billing Cycle"), (250, "Monthly")],
        [(50, "Supply Voltage 230V Single Phase")],
        [(50, "Meter Readings for Meter ID ZZ2243598")],
        [(50, "Type"), (250, "Domestic")],
        [(50, "Sanctioned Load kW")],
    ],
)
def test_a_short_row_of_something_else_under_a_stacked_address_is_cut_and_flagged(row):
    got = extract(
        [BESCOM],
        [HEAD],
        [(50, "ASHA RAO")],
        [(50, "FLAT 4, GREEN APARTMENTS,")],
        [(50, "BENGALURU,")],
        row,
    )
    assert got["service_address"].value == NO_PIN
    assert got["service_address"].needs_review and got["service_address"].confidence < ASK_LLM


@pytest.mark.parametrize(
    "row",
    [
        [(50, "Phase"), (250, "Single")],
        [(50, "Supply Voltage 230V Single Phase")],
        [(50, "Meter Readings for Meter ID ZZ2243598")],
    ],
)
def test_the_same_rows_under_a_labelled_address_are_cut_and_flagged_too(row):
    got = extract(
        [(50, "Service Address"), (250, "FLAT 4, GREEN APARTMENTS,")],
        [(250, "BENGALURU,")],
        [(250, text) if i == 0 else (400, text) for i, (_, text) in enumerate(row)],
    )
    assert got["service_address"].value == NO_PIN
    assert got["service_address"].needs_review


@pytest.mark.parametrize(
    "last",
    [
        [(50, "BENGALURU - 560001"), (300, "Sanctioned Load (kW)"), (440, "2.00")],
        [(50, "WHITEFIELD, BENGALURU"), (300, "Tariff"), (400, "LT-1")],
        [(50, "560001")],
    ],
)
def test_a_short_last_line_of_an_address_with_a_comma_or_a_pin_code_is_still_joined(last):
    got = extract([BESCOM], [HEAD], [(50, "ASHA RAO")], [(50, "FLAT 4, GREEN APARTMENTS,")], last)
    assert got["service_address"].value.startswith("FLAT 4, GREEN APARTMENTS, ")
    assert not got["service_address"].needs_review


# ---- C4. A minus with a space after it ----


@pytest.mark.parametrize(
    "cells",
    [[(350, "- 250.00")], [(350, "–  250.00")], [(350, "-"), (380, "250.00")], [(350, "— 250.00")]],
)
def test_an_amount_after_a_spaced_dash_is_flagged_because_it_may_be_a_credit(cells):
    got = extract([(50, "Net Payable Amount"), *cells])
    settled(got["total_amount"], Decimal("-250.00"))
    assert got["total_amount"].needs_review and got["total_amount"].confidence < ASK_LLM


def test_a_charge_after_a_spaced_dash_is_flagged_too():
    got = extract([(50, "Fixed Charges - 300.00")])
    settled(got["fixed_charges"], Decimal("-300.00"))
    assert got["fixed_charges"].needs_review


@pytest.mark.parametrize("printed", ["300.00", ": 300.00", "= 300.00", "-300.00", "Rs. 300.00"])
def test_other_ways_to_print_an_amount_are_not_flagged(printed):
    got = extract([(50, "Fixed Charges"), (350, printed)])
    assert got["fixed_charges"].value in (Decimal("300.00"), Decimal("-300.00"))
    assert not got["fixed_charges"].needs_review


def test_a_dash_after_a_text_label_is_not_flagged():
    got = extract([(50, "Consumer No - 6049318275")])
    assert got["consumer_number"].value == "6049318275" and not got["consumer_number"].needs_review


# ---- C5. Quantity times rate is the amount ----


@pytest.mark.parametrize(
    ("cells", "amount"),
    [
        ([(250, "104"), (300, "5.80"), (370, "603.20")], "603.20"),
        ([(250, "2"), (300, "150.00"), (370, "300.00")], "300.00"),
        ([(250, "104.50"), (310, "5.80"), (370, "606.10")], "606.10"),
        ([(250, "1,000"), (310, "5.75"), (370, "5,750.00")], "5750.00"),
    ],
)
def test_a_row_where_quantity_times_rate_is_the_amount_is_not_flagged(cells, amount):
    got = extract([(50, "Energy Charges"), *cells])
    assert got["energy_charges"].value == Decimal(amount)
    assert not got["energy_charges"].needs_review and got["energy_charges"].confidence == 0.95


@pytest.mark.parametrize(
    "cells",
    [
        [(250, "104"), (300, "5.80"), (370, "700.00")],
        [(250, "300.00"), (320, "280.00")],
        [(250, "104"), (300, "5.80"), (350, "603.19"), (400, "603.20")],
    ],
)
def test_a_row_where_the_numbers_do_not_multiply_stays_flagged(cells):
    got = extract([(50, "Energy Charges"), *cells])
    settled(got["energy_charges"], Decimal("603.20"), Decimal("300.00"))
    assert got["energy_charges"].needs_review


# ---- Round 4. An address ends at its PIN code ----

UNRECOGNISED = [
    "Page 1 of 2",
    "Thank you for paying on time",
    "Bill No: 0006659527",
    "Date: 18-06-2026",
    "Domestic",
    "Account Number ZB93450000200432 Bank Example",
]


@pytest.mark.parametrize("line", UNRECOGNISED)
def test_nothing_after_the_line_with_the_pin_code_is_part_of_a_stacked_address(line):
    got = extract([BESCOM], [HEAD], [(50, "ASHA RAO")], *TWO_LINES, [(50, line)])
    assert got["service_address"].value == ADDRESS
    assert not got["service_address"].needs_review, "the PIN code is where an address ends"


@pytest.mark.parametrize("line", UNRECOGNISED)
def test_nothing_after_the_line_with_the_pin_code_is_part_of_a_labelled_address(line):
    got = extract(
        [(50, "Service Address"), (250, "FLAT 4, GREEN APARTMENTS,")],
        [(250, "BENGALURU - 560001")],
        [(250, line)],
    )
    assert got["service_address"].value == ADDRESS
    assert not got["service_address"].needs_review


@pytest.mark.parametrize("line", UNRECOGNISED)
def test_a_pin_code_on_the_first_line_ends_the_address_there(line):
    stacked_got = extract(
        [BESCOM], [HEAD], [(50, "ASHA RAO")], [(50, "12 MG ROAD, BLR - 560001")], [(50, line)]
    )
    assert stacked_got["service_address"].value == "12 MG ROAD, BLR - 560001"
    labelled = extract([(50, "Service Address"), (250, "12 MG ROAD, BLR - 560001")], [(250, line)])
    assert labelled["service_address"].value == "12 MG ROAD, BLR - 560001"


@pytest.mark.parametrize("second", ["Tariff Road", "Units Layout"])
def test_without_a_pin_code_in_the_block_the_old_limit_applies(second):
    got = stacked("FLAT 4, GREEN APARTMENTS,", second)
    assert got["service_address"].value == f"FLAT 4, GREEN APARTMENTS, {second}"


@pytest.mark.parametrize("number", ["012345", "1234567", "56000", "5600011"])
def test_a_number_that_is_not_a_pin_code_does_not_end_the_address(number):
    got = stacked(f"FLAT 4, GREEN APARTMENTS, {number}", "BENGALURU")
    assert got["service_address"].value.endswith("BENGALURU")
