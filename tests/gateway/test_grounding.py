"""An LLM's answer is kept only if it is in the text it was given (brief 4.5: no invented values)."""

import pytest

from padpp.gateway.grounding import is_grounded
from tests.gateway.conftest import clean_text

TEXT = clean_text("Tariff LT-1  Domestic.\nOwner <PERSON_1>, and ‹PERSON_7› as printed.")


@pytest.mark.parametrize(
    "answer", ["LT-1 Domestic", "lt-1 domestic", "LT-1\nDomestic", "<PERSON_1>"]
)
def test_an_answer_in_the_text_is_kept_whatever_its_case_or_spacing(answer):
    assert is_grounded(answer, TEXT)


@pytest.mark.parametrize("answer", ["LT-9 Palace", "", "   ", "Domestic Palace"])
def test_an_answer_that_is_not_in_the_text_is_dropped(answer):
    assert not is_grounded(answer, TEXT)


def test_a_token_must_be_one_the_cleaning_made():
    # The text holds "<PERSON_7>" (a document can't print one: it would show as ‹PERSON_7›), but
    # the cleaning made only <PERSON_1>. So an answer naming <PERSON_7> is still dropped.
    text = clean_text("Owner <PERSON_7> and <PERSON_1>.")
    assert is_grounded("<PERSON_1>", text)
    assert not is_grounded("<PERSON_7>", text)
    assert not is_grounded("Owner <PERSON_7>", text)


def test_a_look_alike_of_a_token_is_not_a_token():
    assert not is_grounded("<PERSON_7>", TEXT)


@pytest.mark.parametrize("answer", ["<person_1>", "＜PERSON_7＞"])
def test_a_token_in_another_case_or_with_wide_brackets_is_still_checked(answer):
    assert not is_grounded(answer, clean_text("Owner <PERSON_1> and <person_1> and <PERSON_7>"))
