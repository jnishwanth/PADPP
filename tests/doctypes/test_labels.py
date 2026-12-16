from padpp.doctypes.labels import find_labelled
from padpp.models import Page, Word
from tests.doctypes.conftest import text_page


def page(text: str, confidence: float = 1.0) -> Page:
    return text_page(text, confidence)


def test_label_without_spaces_still_matches():
    assert find_labelled(page("ConsumerNo.6049318275"), ["Consumer No"]).raw == "6049318275"


def test_value_below_the_label():
    hit = find_labelled(page("Due Date     Amount\n15-11-2026   1905.60"), ["Due Date"])
    assert hit.raw == "15-11-2026"


def test_value_right_of_the_label_on_the_same_line():
    assert find_labelled(page("Due Date        15-11-2026"), ["Due Date"]).raw == "15-11-2026"


def test_case_and_a_colon_do_not_matter():
    assert find_labelled(page("DUE DATE :  15-11-2026"), ["due date"]).raw == "15-11-2026"


def test_the_hit_says_where_the_value_is_in_the_page_text():
    p = page("Header\nDue Date        15-11-2026  more")
    hit = find_labelled(p, ["Due Date"])
    assert p.text[hit.start : hit.end] == hit.raw == "15-11-2026"


def test_a_label_in_the_middle_of_a_cell_is_not_a_label():
    # "Interest on Tax" is not the "Tax" line.
    text = "Interest on Tax                0.00\nTax                           81.29"
    assert find_labelled(page(text), ["Tax"]).raw == "81.29"


# ---- Several "Label: value" pairs on one line ----

PAIRS = "Opening KWH: 22150 Closing KWH: 22388 Units Billed: 238"


def _next_label(text):
    return any(text.startswith(f"{label}:") for label in ("Closing KWH", "Units Billed"))


def test_without_inline_a_label_after_another_pair_is_not_found():
    assert find_labelled(page(PAIRS), ["Closing KWH"]) is None


def test_inline_finds_a_label_inside_a_cell_when_a_colon_follows_it():
    hit = find_labelled(page(PAIRS), ["Closing KWH"], inline=True, stop=_next_label)
    assert hit.raw == "22388"


def test_the_value_ends_where_the_next_label_begins():
    hit = find_labelled(page(PAIRS), ["Opening KWH"], inline=True, stop=_next_label)
    p = page(PAIRS)
    assert hit.raw == "22150" and p.text[hit.start : hit.end] == "22150"


def test_inline_needs_a_colon_so_a_longer_name_is_still_not_a_label():
    text = "Interest on Tax 0.00\nTax 81.29"
    assert find_labelled(page(text), ["Tax"], inline=True).raw == "81.29"


def test_inline_needs_a_space_before_the_label():
    # "SC No" is inside "USC No": it is not the label SC No.
    hit = find_labelled(page("USC No: 112093847"), ["SC No"], inline=True)
    assert hit is None


def test_a_label_where_a_cell_starts_is_tried_before_one_inside_a_cell():
    text = "Note Tax: see overleaf 12.00\nTax: 81.29"
    assert find_labelled(page(text), ["Tax"], inline=True).raw == "81.29"


def test_a_label_in_running_text_is_not_a_label():
    text = "Pay by the due date 99 to avoid a fine\nDue Date   15-11-2026"
    assert find_labelled(page(text), ["Due Date"]).raw == "15-11-2026"


def test_a_longer_word_that_starts_like_the_label_is_not_the_label():
    assert find_labelled(page("Taxes     12.00"), ["Tax"]) is None


def test_the_first_label_in_the_list_that_is_on_the_page_wins():
    p = page("Consumer No    1111\nAccount ID     2222")
    assert find_labelled(p, ["Account ID", "Consumer No"]).raw == "2222"
    assert find_labelled(p, ["Consumer No", "Account ID"]).raw == "1111"


def test_a_label_that_is_not_on_the_page_gives_nothing():
    assert find_labelled(page("Some text   12"), ["Due Date"]) is None


def test_a_label_with_no_value_gives_nothing():
    assert find_labelled(page("Due Date"), ["Due Date"]) is None


def test_the_value_is_the_first_cell_that_the_caller_accepts():
    # The text after the label is a description. The amount is the cell at the end.
    p = page("Energy Charges: 104 kWh at Rs 5.80          603.20")
    hit = find_labelled(p, ["Energy Charges"], accept=lambda raw: raw.replace(".", "").isdigit())
    assert hit.raw == "603.20"


def test_with_no_test_given_a_value_must_hold_a_digit():
    assert find_labelled(page("Meter   ZZ22  \n"), ["Meter"]).raw == "ZZ22"
    assert find_labelled(page("Meter   North\nMeter   ZZ22"), ["Meter"]).raw == "ZZ22"


def test_values_under_a_row_of_headings_are_found_by_column():
    text = (
        "RR No.    Account ID     Bill No.        Billing Period     Bill Date\n"
        "ZZ83798    0000200432   0006659527  17-05-2026 - 17-06-2026  18-06-2026"
    )
    p = page(text)
    assert find_labelled(p, ["Account ID"], accept=lambda r: r.isdigit()).raw == "0000200432"
    assert find_labelled(p, ["Bill No."], accept=lambda r: r.isdigit()).raw == "0006659527"
    assert find_labelled(p, ["Bill Date"]).raw == "18-06-2026"
    assert find_labelled(p, ["Billing Period"]).raw == "17-05-2026 - 17-06-2026"


def test_the_value_below_must_stand_in_the_labels_column():
    text = "Due Date          Amount\n                          1905.60"
    assert find_labelled(page(text), ["Due Date"]) is None


def test_a_line_that_starts_with_less_is_taken_off():
    hit = find_labelled(page("Less: Govt subsidy          1,040.00"), ["Govt subsidy"])
    assert hit.raw == "1,040.00" and hit.deducted


def test_a_line_without_less_is_not_taken_off():
    assert not find_labelled(page("Govt subsidy          1,040.00"), ["Govt subsidy"]).deducted


def test_confidence_is_the_lowest_of_the_words_in_the_value():
    p = page("Due Date     15-11-2026", confidence=0.8)
    words = list(p.words)
    words[-1] = Word(words[-1].text, words[-1].start, words[-1].end, words[-1].box, 0.6)
    p = Page(1, p.text, words, True)
    assert find_labelled(p, ["Due Date"]).confidence == 0.6


def test_a_page_with_no_words_still_reads_and_is_fully_trusted():
    p = Page(1, "Due Date     15-11-2026", [], False)
    hit = find_labelled(p, ["Due Date"])
    assert hit.raw == "15-11-2026" and hit.confidence == 1.0
