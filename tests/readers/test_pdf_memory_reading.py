"""A memory reading that fails does not mean the memory is fine."""

import sys
import time

import psutil
import pytest

from padpp.readers import sandbox
from padpp.readers.base import ReadError
from padpp.readers.limits import Limits
from padpp.readers.sandbox import read_pdf_words
from tests.readers import fakes
from tests.readers.test_document import pdf_with_pages

DATA = pdf_with_pages(1)

# ---- 3. A memory reading that fails does not mean the memory is fine ----


def test_two_failed_memory_readings_in_a_row_refuse_the_file(monkeypatch):
    def refused(self):
        raise psutil.AccessDenied()

    monkeypatch.setattr(psutil.Process, "memory_info", refused)
    start = time.perf_counter()
    with pytest.raises(ReadError) as error:
        read_pdf_words(fakes.Sleeper(), DATA, Limits(max_seconds=10, max_memory_bytes=10**12))
    assert str(error.value) == "too_large"
    assert time.perf_counter() - start < 3


def test_one_failed_memory_reading_is_forgiven(monkeypatch):
    real = psutil.Process.memory_info
    calls = []

    def once(self):
        calls.append(1)
        if len(calls) == 1:
            raise psutil.AccessDenied()
        return real(self)

    monkeypatch.setattr(psutil.Process, "memory_info", once)
    assert read_pdf_words(fakes.Slow(), DATA, Limits(max_seconds=10, max_memory_bytes=10**12))


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="address-space limits are Linux")
def test_the_child_has_an_address_space_limit():
    limits = Limits(max_memory_bytes=300 * 2**20)
    assert sandbox.address_space_limit(limits) is not None


def test_there_is_no_address_space_limit_where_the_platform_does_not_keep_it():
    assert (sandbox.address_space_limit(Limits()) is not None) == sys.platform.startswith("linux")
