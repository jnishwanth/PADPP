"""Small PDFs that would make the reader use gigabytes. Each must be refused, quickly and
cheaply, before any text page or layout is built.

The guard has three checks that overlap on purpose (content size, objects, characters), so
these tests alone would not notice one of them going missing. `test_pdf_checks.py` tests each
check with the other two switched off.
"""

import subprocess
import sys

import pytest

from padpp.readers.base import ReadError
from padpp.readers.document import Limits
from padpp.readers.pdf_guard import check_pdf
from synthetic.generate import TEMPLATES, draw
from tests.readers import crafted
from tests.readers.conftest import CONFIG
from tests.readers.test_document import _CHILD


def refused(data: bytes, limits: Limits) -> str:
    try:
        check_pdf(data, limits)
    except ReadError as error:
        return str(error)
    return "passed"


# ---- End to end, in a process of its own so that its memory is its own ----


@pytest.mark.parametrize(
    "name,make",
    [
        ("200,000 lines drawn on one spot", lambda: crafted.overlapping(200_000)),
        ("1,000,000 lines drawn on one spot", lambda: crafted.overlapping(1_000_000)),
        ("200,000 lines, each a little lower", lambda: crafted.moving(200_000)),
        ("one string of 400 million characters", lambda: crafted.one_string(400_000_000)),
        ("a form of 400 million characters", lambda: crafted.drawing_a_form(400_000_000)),
    ],
)
def test_a_small_pdf_that_holds_far_too_much__quickly_and_cheaply(name, make):
    data = make()
    assert len(data) < 500_000
    run = subprocess.run(
        [sys.executable, "-c", _CHILD, str(CONFIG)], input=data, capture_output=True, check=True
    )
    code, seconds, grown = run.stdout.decode().split()
    # ru_maxrss is in bytes on macOS and in kilobytes on Linux.
    megabytes = float(grown) / (1e6 if sys.platform == "darwin" else 1e3)
    assert (code, float(seconds) < 2, megabytes < 300) == ("too_large", True, True), name


# ---- The samples are nowhere near the limits ----


@pytest.mark.parametrize("template", [t for t in TEMPLATES if not t.startswith("table")])
def test_the_digital_samples_pass_the_guard(template):
    data, _ = draw(template, 1)
    assert refused(data, Limits()) == "passed"
