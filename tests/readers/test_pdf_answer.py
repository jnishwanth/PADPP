"""The answer from the child is data, never a pickle."""

import json
import pickle

import pytest

from padpp.readers import sandbox
from padpp.readers.base import PageWords, RawWord, ReadError
from padpp.readers.limits import Limits
from padpp.readers.sandbox import read_pdf_words
from tests.readers import fakes
from tests.readers.test_document import pdf_with_pages

DATA = pdf_with_pages(1)

# ---- 4. The answer is data, never a pickle ----

PAGES = [PageWords(600.0, 800.0, [RawWord("hello", (1.0, 2.0, 3.0, 4.0), 1.0)])]


def answer(**parts) -> bytes:
    return json.dumps(parts).encode()


def test_a_good_answer_is_read():
    sent = sandbox.encode_pages(PAGES)
    assert sandbox.parse_answer(sent) == PAGES


@pytest.mark.parametrize(
    "bad",
    [
        pickle.dumps(PAGES),
        b"",
        b"not json",
        b"[]",
        answer(pages="no"),
        answer(pages=[{"width": "wide", "height": 1, "words": []}]),
        answer(pages=[{"width": True, "height": 1, "words": []}]),
        answer(
            pages=[
                {
                    "width": 1,
                    "height": 1,
                    "words": [{"text": 5, "box": [0, 0, 1, 1], "confidence": 1}],
                }
            ]
        ),
        answer(
            pages=[
                {
                    "width": 1,
                    "height": 1,
                    "words": [{"text": "a", "box": [0, 0, 1], "confidence": 1}],
                }
            ]
        ),
        answer(
            pages=[
                {
                    "width": 1,
                    "height": 1,
                    "words": [{"text": "a", "box": [0, 0, 1, "x"], "confidence": 1}],
                }
            ]
        ),
        answer(pages=[{"width": 1, "height": 1, "words": [{"text": "a", "box": [0, 0, 1, 1]}]}]),
        answer(pages=[{"width": 1, "height": 1}]),
        answer(pages=[1]),
        answer(error=7),
    ],
)
def test_an_answer_of_the_wrong_shape_is_a_damaged_file(bad):
    with pytest.raises(ReadError) as error:
        sandbox.parse_answer(bad)
    assert str(error.value) == "damaged_file"


def test_an_error_code_is_passed_on_only_if_it_is_one_of_ours():
    with pytest.raises(ReadError) as error:
        sandbox.parse_answer(answer(error="too_many_pages"))
    assert str(error.value) == "too_many_pages"
    with pytest.raises(ReadError) as error:
        sandbox.parse_answer(answer(error="Murugan Selvaraj"))
    assert str(error.value) == "damaged_file"


def test_a_reader_that_returns_the_wrong_thing_is_a_damaged_file():
    with pytest.raises(ReadError) as error:
        read_pdf_words(fakes.Garbage(), DATA, Limits(max_seconds=10))
    assert str(error.value) == "damaged_file"
