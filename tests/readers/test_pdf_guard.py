"""The look at a PDF before it is read. Its checks overlap with the reader's on purpose, so
each has its own test."""

import pytest

from padpp.readers.base import ReadError
from padpp.readers.document import Limits
from padpp.readers.pdf_guard import check_pdf
from tests.readers.test_document import locked_pdf, pdf_with_pages


def test_the_guard_refuses_too_many_pages_before_any_page_is_read():
    with pytest.raises(ReadError) as e:
        check_pdf(pdf_with_pages(3), Limits(max_pages=2))
    assert str(e.value) == "too_many_pages"


@pytest.mark.parametrize(
    "data,code", [(locked_pdf(), "password_protected"), (b"%PDF-1.7 broken", "damaged_file")]
)
def test_the_guard_gives_the_same_codes_for_a_locked_or_broken_file(data, code):
    with pytest.raises(ReadError) as e:
        check_pdf(data, Limits())
    assert str(e.value) == code and e.value.__cause__ is None
