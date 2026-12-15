"""Lines that belong together, found by where their words sit, not by their order."""

from padpp.doctypes.blocks import lines_below
from padpp.readers.base import PageWords, RawWord
from padpp.readers.layout import build_page

CHAR = 5.0
HEIGHT = 9.0
LEADING = 12.0


def word(text: str, x: float, line: float) -> RawWord:
    top = 100 + line * LEADING
    return RawWord(text, (x, top, x + CHAR * len(text), top + HEIGHT), 1.0)


def run(text: str, x: float, line: float, right: bool = False) -> list[RawWord]:
    """The words of one run of text, left to right. With `right`, x is where it ends."""
    if right:
        x -= CHAR * len(text)
    words = []
    for part in text.split(" "):
        words.append(word(part, x, line))
        x += CHAR * (len(part) + 1)
    return words


def page_of(*runs: list[RawWord]):
    return build_page(PageWords(600, 800, [w for r in runs for w in r]), 1, False)


def below(page, label_text: str, left_only: bool = False):
    start = page.text.index(label_text)
    return lines_below(page, start, start + len(label_text), left_only)


def texts(segments):
    return [s.text for s in segments]


def test_lines_of_one_column_join_even_with_another_columns_words_between():
    page = page_of(
        run("Address:", 50, 0),
        run("12 MAIN ROAD,", 50, 1),
        run("Tariff LT-1", 300, 1.5),  # the next column, between the two lines
        run("SECOND LINE, TOWN", 50, 2),
        run("Load 2.00", 300, 2),
    )
    assert texts(below(page, "Address:")) == ["12 MAIN ROAD,", "SECOND LINE, TOWN"]


def test_the_next_columns_words_on_a_line_are_not_part_of_the_address():
    page = page_of(
        run("12 MAIN ROAD,", 50, 0), run("TOWN - 560066", 50, 1), run("Load 2.00", 300, 1)
    )
    got = below(page, "12 MAIN ROAD,")
    assert texts(got) == ["TOWN - 560066"]


def test_a_line_in_the_same_column_but_far_below_is_not_joined():
    page = page_of(
        run("12 MAIN ROAD,", 50, 0), run("TOWN - 560066", 50, 1), run("Meter Readings", 50, 3)
    )
    assert texts(below(page, "12 MAIN ROAD,")) == ["TOWN - 560066"]


def test_a_line_that_starts_further_in_is_not_joined_when_left_aligned():
    page = page_of(run("12 MAIN ROAD,", 50, 0), run("Other thing", 120, 1))
    assert below(page, "12 MAIN ROAD,") == []


def test_right_aligned_lines_join_by_their_right_edge():
    page = page_of(
        run("FLAT A1, VAIGAI ENCLAVE, NO. 4/6,", 400, 0, right=True),
        run("Distribution ERODE", 50, 1),
        run("THENDRAL NAGAR 2ND STREET,", 400, 1, right=True),
        run("PERUNDURAI, ERODE - 638052", 400, 2, right=True),
        run("L0074471178961193", 400, 3.5, right=True),  # the next row, too far below
    )
    assert texts(below(page, "FLAT A1, VAIGAI ENCLAVE, NO. 4/6,")) == [
        "THENDRAL NAGAR 2ND STREET,",
        "PERUNDURAI, ERODE - 638052",
    ]


def test_left_only_ignores_a_right_edge_that_happens_to_match():
    page = page_of(run("Name & Address:", 50, 0), run("RAO", 50 + 5 * 12, 1))
    assert below(page, "Name & Address:", left_only=True) == []


def test_each_segment_knows_its_place_and_how_sure_its_words_are():
    page = page_of(run("12 MAIN ROAD,", 50, 0), run("TOWN", 50, 1))
    (segment,) = below(page, "12 MAIN ROAD,")
    assert page.text[segment.start : segment.end] == "TOWN"
    assert segment.box[0] == 50 and segment.confidence == 1.0


def test_a_page_without_boxes_joins_nothing():
    from tests.doctypes.conftest import text_page

    page = text_page("12 MAIN ROAD,\nTOWN - 560066")
    assert lines_below(page, 0, len("12 MAIN ROAD,")) == []


def test_a_row_label_between_the_label_column_and_the_line_ends_the_block():
    # The next row of a box is "Invoice No" and its value, set against the same right edge.
    page = page_of(
        run("Address", 300, 0),
        run("FLAT A1, VAIGAI ENCLAVE,", 500, 0, right=True),
        run("PERUNDURAI, ERODE - 638052", 500, 1, right=True),
        run("Invoice No", 300, 2),
        run("L0074471178961193", 500, 2, right=True),
    )
    cell = "FLAT A1, VAIGAI ENCLAVE,"
    start = page.text.index(cell)
    assert texts(lines_below(page, start, start + len(cell))) == [
        "PERUNDURAI, ERODE - 638052",
        "L0074471178961193",
    ]
    assert texts(lines_below(page, start, start + len(cell), column_from=300)) == [
        "PERUNDURAI, ERODE - 638052"
    ]
