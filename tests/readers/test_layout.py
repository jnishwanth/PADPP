"""build_page: words with positions become lines of text."""

import re

import pytest

from padpp.readers.base import PageWords, RawWord
from padpp.readers.layout import build_page


def page_of(*words: tuple[str, tuple[float, float, float, float]]):
    return build_page(PageWords(600, 800, [RawWord(t, box, 1.0) for t, box in words]), 1, False)


def test_words_on_one_row_become_one_line():
    page = build_page(
        PageWords(
            600,
            800,
            [RawWord("245", (300, 100, 330, 112), 1), RawWord("Units", (50, 101, 90, 113), 1)],
        ),
        1,
        False,
    )
    assert re.fullmatch(r"Units {3,}245", page.text)
    assert page.text[page.words[1].start : page.words[1].end] == "245"


def test_a_normal_gap_is_one_space():
    page = page_of(("Due", (50, 100, 74, 112)), ("Date", (78, 100, 102, 112)))
    assert page.text == "Due Date"


def test_a_wider_gap_gets_more_spaces_in_proportion():
    # Characters are 6 points wide. 30 points is five characters.
    page = page_of(
        ("Name", (0, 100, 24, 112)), ("Ravi", (54, 100, 78, 112)), ("Kumar", (180, 100, 210, 112))
    )
    first, second = re.fullmatch(r"Name( +)Ravi( +)Kumar", page.text).groups()
    assert 4 <= len(first) <= 6
    assert len(second) > len(first)


def test_rows_come_out_top_to_bottom_whatever_the_order_given():
    page = page_of(
        ("third", (50, 140, 80, 152)),
        ("first", (50, 100, 80, 112)),
        ("second", (50, 120, 80, 132)),
    )
    assert page.text == "first\nsecond\nthird"


def test_a_word_a_little_off_the_row_stays_on_it():
    # Tops differ by 4 points on a 12 point line, so the middles are within half a line.
    page = page_of(("Total", (50, 100, 80, 112)), ("878.00", (300, 104, 340, 116)))
    assert "\n" not in page.text


def test_a_word_a_line_below_starts_a_new_line():
    page = page_of(("Total", (50, 100, 80, 112)), ("878.00", (50, 113, 90, 125)))
    assert page.text == "Total\n878.00"


def test_every_word_can_be_found_in_the_text_by_its_offsets():
    page = page_of(
        ("Account", (50, 100, 100, 112)),
        ("ID", (104, 100, 116, 112)),
        ("0000200432", (300, 100, 360, 112)),
        ("Due", (50, 130, 72, 142)),
        ("03-07-2026", (300, 130, 360, 142)),
    )
    assert (
        [page.text[w.start : w.end] for w in page.words]
        == [w.text for w in page.words]
        == ["Account", "ID", "0000200432", "Due", "03-07-2026"]
    )
    assert page.words[0].box == (50, 100, 100, 112)


def test_a_label_above_a_value_keeps_the_value_under_it():
    # The BESCOM header row: each value sits under its label, so the words must line up.
    page = page_of(
        ("Account", (50, 100, 100, 112)),
        ("Due", (300, 100, 324, 112)),
        ("0000200432", (50, 130, 110, 142)),
        ("03-07-2026", (300, 130, 360, 142)),
    )
    top, bottom = page.text.split("\n")
    assert top.index("Due") == bottom.index("03-07-2026")


def test_a_page_with_no_words_has_no_text():
    page = page_of()
    assert (page.text, page.words, page.is_scan) == ("", [], False)


def test_blank_words_are_dropped_and_inner_whitespace_is_squeezed():
    page = page_of(("  ", (0, 0, 5, 10)), ("a\nb", (10, 0, 30, 10)))
    assert page.text == "a b"
    assert page.text[page.words[0].start : page.words[0].end] == "a b"


def test_the_number_and_language_are_kept():
    page = build_page(PageWords(600, 800, []), 3, True, "ta")
    assert (page.number, page.is_scan, page.language) == (3, True, "ta")


@pytest.mark.parametrize("count", [1, 2000])
def test_a_page_with_many_words_is_built_quickly(count):
    words = [
        RawWord("w", (i % 50 * 10, i // 50 * 14, i % 50 * 10 + 6, i // 50 * 14 + 12), 1)
        for i in range(count)
    ]
    assert len(build_page(PageWords(600, 800, words), 1, False).words) == count


# ---- Where a line starts ----


def row_of(top: float, *at: tuple[str, float]):
    """Words of 6 points a character, side by side from the given left edges."""
    return [(text, (left, top, left + 6 * len(text), top + 12)) for text, left in at]


def test_a_heading_with_no_word_at_the_left_stays_above_its_values():
    # The Tamil Nadu energy table: "Reading Date Status" starts in the second column.
    page = page_of(
        *row_of(100, ("Reading", 300), ("Date", 400), ("Status", 500)),
        *row_of(120, ("Final", 50), ("23,461", 300), ("24-09-2026", 400), ("Normal", 500)),
    )
    head, value = page.text.split("\n")
    assert head.index("Reading") == value.index("23,461")
    assert head.index("Date") == value.index("24-09-2026")
    assert head.index("Status") == value.index("Normal")


def test_a_line_in_the_right_hand_box_keeps_its_indent():
    # Address line 3 sits in the right-hand box. It must not read as if it were in the left one.
    page = page_of(
        *row_of(100, ("Section", 50), ("PERUNDURAI", 200), ("Address", 300), ("FLAT", 400)),
        *row_of(140, ("PERUNDURAI,", 400), ("ERODE", 470)),
    )
    above, below = page.text.split("\n")
    assert below.startswith(" " * 3)
    assert below.index("PERUNDURAI,") == above.index("FLAT")


def test_the_leftmost_word_on_the_page_is_not_indented():
    page = page_of(*row_of(100, ("Name", 50)), *row_of(120, ("Total", 50), ("878", 300)))
    assert all(not line.startswith(" ") for line in page.text.split("\n"))


def test_offsets_still_find_each_word_when_lines_are_indented():
    page = page_of(*row_of(100, ("Name", 50)), *row_of(120, ("Tariff", 300), ("LT-1", 400)))
    assert [page.text[w.start : w.end] for w in page.words] == ["Name", "Tariff", "LT-1"]
