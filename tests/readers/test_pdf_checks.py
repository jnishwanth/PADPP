"""Each of the guard's three checks on its own: the other two are set so high that they cannot
object, so each test fails when only its own check is removed."""

import base64
import binascii
import io

import pytest
from reportlab.lib import pdfencrypt
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from padpp.readers.base import ReadError
from padpp.readers.document import Limits
from padpp.readers.pdf_guard import check_pdf
from tests.readers import crafted

NO_LIMIT = 10**12


def only(**limits: int) -> Limits:
    """Limits with the three page checks out of the way, except those named."""
    nothing = {"max_page_objects": NO_LIMIT, "max_page_bytes": NO_LIMIT, "max_page_chars": NO_LIMIT}
    return Limits(**nothing | limits)


def refused(data: bytes, limits: Limits) -> str:
    try:
        check_pdf(data, limits)
    except ReadError as error:
        return str(error)
    return "passed"


def test_too_many_objects_on_a_page():
    few, many = crafted.many_objects(4_000), crafted.many_objects(6_000)
    assert len(many) < 100_000
    only_objects = only(max_page_objects=5_000)
    assert (refused(few, only_objects), refused(many, only_objects)) == ("passed", "too_large")


def test_too_much_content_on_a_page():
    # One object, and fewer characters than the limit would allow, so only the size can object.
    only_size = only(max_page_bytes=2_000_000)
    assert refused(crafted.one_string(1_500_000), only_size) == "passed"
    assert refused(crafted.one_string(3_000_000), only_size) == "too_large"


def test_too_much_content_in_a_form_the_page_draws():
    only_size = only(max_page_bytes=2_000_000)
    assert refused(crafted.drawing_a_form(1_500_000), only_size) == "passed"
    assert refused(crafted.drawing_a_form(3_000_000), only_size) == "too_large"


def test_content_that_cannot_be_measured_cheaply_counts_as_too_large():
    # LZW can't be measured without decoding it all, so it is not read, whatever it holds.
    data = crafted.pdf_with(b"\x80\x0b\x60\x50", filter=b"/LZWDecode")
    assert refused(data, only(max_page_bytes=2_000_000)) == "too_large"
    assert refused(data, only()) == "too_large"


def test_a_page_with_no_filter_is_measured_as_it_is():
    plain = crafted.pdf_with(b"BT /F1 6 Tf (a) Tj ET", filter=b"")
    only_size = only(max_page_bytes=2_000_000)
    assert refused(plain, only_size) == "passed"
    assert refused(plain, only(max_page_bytes=10)) == "too_large"


def test_text_encoding_around_the_deflate_is_looked_through():
    # reportlab writes ASCII85 over Flate, so every one of our own samples has it.
    packed = base64.a85encode(crafted.deflated([crafted.HEAD, b"(x" * 1, b") Tj", crafted.TAIL]))
    wrapped = packed + b"~>"
    small = crafted.pdf_with(wrapped, filter=b"[/ASCII85Decode /FlateDecode]")
    only_size = only(max_page_bytes=2_000_000)
    assert refused(small, only_size) == "passed"
    big = base64.a85encode(
        crafted.deflated(
            [crafted.HEAD, b"1 0 0 1 10 700 Tm (", b"x" * 3_000_000, b") Tj", crafted.TAIL]
        )
    )
    assert (
        refused(crafted.pdf_with(big + b"~>", filter=b"[/ASCII85Decode /FlateDecode]"), only_size)
        == "too_large"
    )
    hexed = binascii.hexlify(
        crafted.deflated(
            [crafted.HEAD, b"1 0 0 1 10 700 Tm (", b"x" * 3_000_000, b") Tj", crafted.TAIL]
        )
    )
    assert (
        refused(crafted.pdf_with(hexed + b">", filter=b"[/ASCIIHexDecode /FlateDecode]"), only_size)
        == "too_large"
    )


def test_too_many_characters_on_a_page():
    only_chars = only(max_page_chars=20_000)
    assert refused(crafted.one_string(10_000), only_chars) == "passed"
    assert refused(crafted.one_string(30_000), only_chars) == "too_large"


def test_an_encrypted_page_is_measured_too():
    # Encrypted with no password to open: the content has to be decrypted before it can be
    # measured, or the guard would see noise and measure nothing.
    file = io.BytesIO()
    canvas = Canvas(
        file,
        pagesize=A4,
        encrypt=pdfencrypt.StandardEncryption("", ownerPassword="owner", canPrint=1),
    )
    canvas.drawString(10, 700, "x" * 3_000_000)
    canvas.save()
    only_size = only(max_page_bytes=2_000_000)
    assert refused(file.getvalue(), only_size) == "too_large"


# ---- The page draws forms: what that costs is counted, and the text page is not built ----

_IN_A_CHILD = """
import sys
from padpp.readers.base import ReadError
from padpp.readers.limits import Limits
from padpp.readers.pdf_guard import check_pdf
try:
    check_pdf(sys.stdin.buffer.read(), Limits(**eval(sys.argv[1])))
    print("passed")
except ReadError as error:
    print(error)
"""


def refused_quickly(data: bytes, **limits: int) -> str:
    """The guard in a process of its own with five seconds to answer, so that a guard that
    loops fails the test instead of hanging it."""
    import subprocess
    import sys

    nothing = {"max_page_objects": NO_LIMIT, "max_page_bytes": NO_LIMIT, "max_page_chars": NO_LIMIT}
    run = subprocess.run(
        [sys.executable, "-c", _IN_A_CHILD, repr(nothing | limits)],
        input=data,
        capture_output=True,
        timeout=5,
        check=True,
    )
    return run.stdout.decode().strip()


def test_a_form_is_counted_each_time_it_is_drawn():
    only_cost = {"max_page_bytes": 2_000_000}
    assert refused_quickly(crafted.form_drawn(100_000, 10), **only_cost) == "passed"
    assert refused_quickly(crafted.form_drawn(100_000, 40), **only_cost) == "too_large"
    assert refused_quickly(crafted.form_drawn(1_000, 5_000), **only_cost) == "too_large"


def test_forms_inside_forms_are_counted_by_multiplying():
    only_cost = {"max_page_bytes": 2_000_000}
    assert refused_quickly(crafted.forms_nested(3, 10), **only_cost) == "passed"
    assert refused_quickly(crafted.forms_nested(7, 10), **only_cost) == "too_large"


def test_a_form_that_draws_itself_is_refused():
    assert refused_quickly(crafted.form_drawing_itself(), max_page_bytes=2_000_000) == "too_large"


def test_the_text_page_is_not_built_for_a_page_that_draws_forms():
    # 30,000 characters in a form drawn once: under the cost limit, over the character limit.
    # The character count builds pdfium's text page, which is what must not happen here.
    data = crafted.form_drawn(30_000, 1)
    assert refused_quickly(data, max_page_chars=20_000) == "passed"
    # Without forms the character count still runs.
    assert refused_quickly(crafted.one_string(30_000), max_page_chars=20_000) == "too_large"


@pytest.mark.parametrize(
    "make",
    [
        lambda: crafted.refers_to_itself(True),
        crafted.reference_loop,
    ],
)
def test_a_reference_that_never_ends_is_refused_at_once_as_damaged(make):
    assert refused_quickly(make(), max_page_bytes=2_000_000) == "damaged_file"


def test_a_reference_that_is_never_followed_does_not_hold_the_guard_up():
    assert refused_quickly(crafted.refers_to_itself(False)) in ("passed", "damaged_file")
