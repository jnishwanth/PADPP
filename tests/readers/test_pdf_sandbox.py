"""The PDF step runs in a process of its own, with a time limit and a memory ceiling.

A size check cannot foresee every way a small file makes a reader work for minutes or take
gigabytes. So whatever gets past the checks is stopped from outside. Each test here fails when
only the one thing it names is removed.
"""

import subprocess
import sys
import time

import psutil
import pytest

from padpp.readers.base import ReadError
from padpp.readers.limits import Limits
from padpp.readers.sandbox import read_pdf_words
from tests.readers import crafted, fakes
from tests.readers.test_document import pdf_with_pages

SMALL = Limits(max_seconds=3, max_memory_bytes=400 * 2**20)
DATA = pdf_with_pages(1)


def code_of(reader, limits=SMALL, data=DATA) -> str:
    with pytest.raises(ReadError) as error:
        read_pdf_words(reader, data, limits)
    return str(error.value)


def test_the_words_come_back_through_the_pipe():
    assert read_pdf_words(fakes.Fine(), DATA, SMALL) == fakes.ONE_PAGE


def test_a_reader_that_runs_too_long_is_stopped_when_the_time_is_up():
    start = time.perf_counter()
    limits = Limits(max_seconds=1, max_memory_bytes=10**12)
    assert code_of(fakes.Sleeper(), limits) == "too_large"
    assert 1 <= time.perf_counter() - start < 5


def test_a_reader_that_takes_too_much_memory_is_stopped_at_the_ceiling():
    start = time.perf_counter()
    limits = Limits(max_seconds=60, max_memory_bytes=300 * 2**20)
    assert code_of(fakes.Hog(), limits) == "too_large"
    assert time.perf_counter() - start < 10


def test_a_reader_that_dies_is_a_damaged_file():
    assert code_of(fakes.Crasher()) == "damaged_file"


def test_an_error_from_the_reader_travels_as_a_code_and_nothing_else():
    assert code_of(fakes.Refuser()) == "password_protected"
    with pytest.raises(ReadError) as error:
        read_pdf_words(fakes.Raiser(), DATA, SMALL)
    assert str(error.value) == "damaged_file"
    assert "Murugan" not in repr(error.value) and error.value.__cause__ is None


def test_the_guard_runs_inside_the_process_too():
    assert code_of(fakes.Fine(), data=pdf_with_pages(31)) == "too_many_pages"
    assert code_of(fakes.Fine(), data=crafted.forms_nested(7, 10)) == "too_large"


def test_no_process_is_left_behind():
    before = set(psutil.Process().children())
    code_of(fakes.Sleeper(), Limits(max_seconds=1, max_memory_bytes=10**12))
    code_of(fakes.Hog(), Limits(max_seconds=60, max_memory_bytes=200 * 2**20))
    assert set(psutil.Process().children()) == before


# ---- The three ways round 2 was open, from outside, with both processes measured ----

_RUN = """
import resource, sys, time
from pathlib import Path
from padpp.readers.base import ReadError
from padpp.readers.document import load_tools, read_document
from padpp.readers.limits import Limits

tools = load_tools(Path(sys.argv[1]), Limits(max_seconds=3, max_memory_bytes=400 * 2**20))
data = sys.stdin.buffer.read()
# This process: only what reading adds (the libraries' own size differs by platform and build).
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
start = time.perf_counter()
try:
    read_document(data, tools)
    code = "read"
except ReadError as error:
    code = str(error)
mine = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before
child = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
print(code, time.perf_counter() - start, mine, child)
"""


@pytest.mark.parametrize(
    "name,make,code",
    [
        ("negative character spacing", lambda: crafted.stacked(1_900_000), "too_large"),
        ("a big form drawn 4,000 times", lambda: crafted.form_drawn(100_000, 4_000), "too_large"),
        ("a form drawn 5,000 times", lambda: crafted.form_drawn(1_000, 5_000), "too_large"),
        ("forms nested seven deep", lambda: crafted.forms_nested(7, 10), "too_large"),
        ("a resource that is itself, never used", lambda: crafted.refers_to_itself(False), "read"),
        ("a resource that is used", lambda: crafted.refers_to_itself(True), "damaged_file"),
        ("two resources that are each other", crafted.reference_loop, "damaged_file"),
        ("a form that draws itself", crafted.form_drawing_itself, "too_large"),
    ],
)
def test_each_trick_is_refused_within_the_limits(name, make, code):
    from tests.readers.conftest import CONFIG

    run = subprocess.run(
        [sys.executable, "-c", _RUN, str(CONFIG)],
        input=make(),
        capture_output=True,
        check=True,
        timeout=30,
    )
    got, seconds, mine, child = run.stdout.decode().split()
    scale = 1e6 if sys.platform == "darwin" else 1e3  # ru_maxrss: bytes on macOS, KB on Linux
    # The ceiling is polled, so the child may pass it a little before it is stopped.
    assert (got, float(seconds) < 6, float(mine) / scale < 300, float(child) / scale < 800) == (
        code,
        True,
        True,
        True,
    ), name


@pytest.mark.parametrize(
    "template", ["bill_bescom", "bill_tangedco", "deed_simple", "notice_circular"]
)
def test_a_sample_read_through_the_sandbox_has_exactly_the_same_words(template, tools):
    from padpp.readers.document import read_document
    from padpp.readers.layout import build_page
    from synthetic.generate import draw

    data, _ = draw(template, 1)
    direct = [build_page(p, n, False) for n, p in enumerate(tools.pdf_reader.read_words(data), 1)]
    assert read_document(data, tools).pages == direct


def test_the_cost_of_starting_a_process_per_document():
    # Not a limit, a number for the build log: printed with -s.
    start = time.perf_counter()
    for _ in range(3):
        read_pdf_words(fakes.Fine(), DATA, SMALL)
    each = (time.perf_counter() - start) / 3
    print(f"\nsandbox start-up, per document: {each * 1000:.0f} ms")
    assert each < 5
