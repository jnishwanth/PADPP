"""Hiding what is inside one written value, for a field that is words (a boundary)."""

import pytest

from padpp.models import Kind, Sensitivity
from padpp.privacy.detectors.context import ContextDetector
from padpp.privacy.detectors.id_shapes import IdShapes
from padpp.privacy.finder import PiiFinder
from padpp.privacy.inline import hide_inside
from padpp.privacy.searched import search
from padpp.privacy.tokens import TokenBook

LEVEL = Sensitivity.RESTRICTED


@pytest.fixture
def finder():
    detectors = [IdShapes(), ContextDetector()]
    return PiiFinder(detectors, required=[d.name for d in detectors])


def hide(value, rules, finder, book=None, known=()):
    book = book or TokenBook("d1")
    return hide_inside(value, search(finder, value, "en", known), book, rules, LEVEL)


def test_a_name_and_a_number_inside_are_hidden_and_the_rest_keeps_its_words(rules, finder):
    shown = hide("Plot No. 31-H belonging to Thiru. S. Manimaran", rules, finder)
    assert shown.startswith("Plot No. <PLOT_NO_1> belonging to")
    assert "<PERSON_" in shown and "Manimaran" not in shown and "31-H" not in shown


def test_a_value_with_nothing_personal_inside_is_returned_as_written(rules, finder):
    assert hide("20 feet wide road", rules, finder) == "20 feet wide road"


def test_a_value_that_wrapped_in_the_page_is_one_line_here(rules, finder):
    shown = hide(
        "Land in Survey No. 9780/15 belonging to Tmt. Kayalvizhi Ezhilarasan", rules, finder
    )
    assert "<SURVEY_NO_1>" in shown and "Kayalvizhi" not in shown and "Ezhilarasan" not in shown


def test_the_same_person_has_the_same_token_in_the_value_and_elsewhere(rules, finder):
    book = TokenBook("d1")
    token = book.token_for(Kind.PERSON, "S. Manimaran")
    assert token in hide("Plot No. 31-H belonging to Thiru. S. Manimaran", rules, finder, book)


def test_a_value_the_rules_already_read_is_hidden_by_what_they_read(rules, finder):
    shown = hide(
        "Land of Murugan Selvaraj", rules, finder, known=[(Kind.PERSON, "Murugan Selvaraj")]
    )
    assert "Murugan" not in shown and shown.startswith("Land of <PERSON_")


def test_a_kind_that_is_masked_in_output_is_masked(rules, finder):
    shown = hide("Held by Aadhaar No. 2345 6789 0123 since then.", rules, finder)
    assert "2345 6789" not in shown and "XXXX" in shown


def test_a_search_of_another_text_is_refused(rules, finder):
    searched = search(finder, "20 feet wide road", "en")
    with pytest.raises(Exception, match=r"(?i)text|search"):
        hide_inside("Plot No. 31-H", searched, TokenBook("d1"), rules, LEVEL)
