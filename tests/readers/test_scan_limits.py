"""A scan or a photo is a file someone else made. Turning it into pixels must not cost more
than the limits allow, whatever it claims to be, and what it says must never be shown.
"""

import io
import struct
import time
import zlib
from dataclasses import replace

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from padpp.readers.base import ReadError
from padpp.readers.document import read_document
from padpp.readers.limits import Limits
from padpp.readers.page_images import render_pages
from synthetic.generate import make
from tests.helpers import joined


class Counting:
    name = "counting"
    languages = frozenset({"en"})

    def __init__(self):
        self.calls = 0

    def read_words(self, image, language):
        from padpp.readers.base import PageWords

        self.calls += 1
        return PageWords(float(image.shape[1]), float(image.shape[0]), [])


def refused(data: bytes, tools) -> str:
    with pytest.raises(ReadError) as error:
        read_document(data, tools)
    assert error.value.__cause__ is None
    return error.value.code


def png_claiming(width: int, height: int) -> bytes:
    """A PNG of a few bytes that says it is this big. No library may believe it."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00" * 10))
        + chunk(b"IEND", b"")
    )


def test_a_picture_that_claims_a_huge_size_is_refused_before_it_is_opened(tools):
    start = time.perf_counter()
    assert refused(png_claiming(60_000, 60_000), tools) == "too_large"
    assert time.perf_counter() - start < 10


def test_a_real_picture_over_the_pixel_limit_is_refused(tools):
    file = io.BytesIO()
    Image.new("L", (8000, 7000), 255).save(file, "PNG")  # 56 million dots
    assert len(file.getvalue()) < 1_000_000  # small to send, large once opened
    assert refused(file.getvalue(), tools) == "too_large"


def test_the_pixel_limit_is_the_limit_given(tools):
    file = io.BytesIO()
    Image.new("L", (400, 300), 255).save(file, "PNG")
    small = replace(tools, limits=Limits(max_page_pixels=100_000))
    assert refused(file.getvalue(), small) == "too_large"
    roomy = replace(small, limits=Limits(max_page_pixels=120_000))
    assert len(read_document(file.getvalue(), roomy).pages) == 1


def test_a_pdf_page_that_would_be_huge_at_300_dpi_is_refused(tools):
    file = io.BytesIO()
    canvas = Canvas(file, pagesize=(14_000, 14_000))  # about 194 inches a side
    canvas.drawString(100, 100, "x")
    canvas.save()
    # Its text is too short to be read as text, so it is a page that needs OCR, and the page
    # is too large to draw.
    assert refused(file.getvalue(), tools) == "too_large"


def test_more_pages_than_the_limit_are_refused_before_any_is_drawn():
    one = make("bill_tangedco_scan", 1).data
    with pytest.raises(ReadError) as error:
        render_pages(joined(*[(one, [0])] * 31), "pdf", Limits())
    assert error.value.code == "too_many_pages"


def test_thirty_pages_are_allowed(tools):
    one = make("bill_tangedco_scan", 1).data
    engine = Counting()
    doc = read_document(joined(*[(one, [0])] * 30), replace(tools, ocr_engine=engine))
    assert len(doc.pages) == 30 and engine.calls >= 30


def test_only_the_pages_asked_for_are_drawn():
    deed = make("deed_multi_scan", 1).data
    pages = render_pages(deed, "pdf", Limits(), only=[1, 3])
    assert len(pages) == 2 and all(p.pixels().shape == (p.height, p.width) for p in pages)
    assert pages[0].width == pytest.approx(2481, abs=2)  # A4 at 300 dots per inch


def test_drawing_pages_stops_at_the_time_limit():
    start = time.perf_counter()
    with pytest.raises(ReadError) as error:
        render_pages(make("deed_multi_scan", 1).data, "pdf", Limits(max_seconds=0.05))
    assert error.value.code == "too_large"
    assert time.perf_counter() - start < 10


def test_drawing_pages_stops_at_the_memory_ceiling():
    # A fresh Python with numpy, Pillow and pdfium loaded takes more than this.
    with pytest.raises(ReadError) as error:
        render_pages(make("deed_multi_scan", 1).data, "pdf", Limits(max_memory_bytes=20 * 2**20))
    assert error.value.code == "too_large"


def test_the_drawing_process_is_gone_afterwards():
    import psutil

    before = {p.pid for p in psutil.Process().children(recursive=True)}
    render_pages(make("bill_tangedco_scan", 1).data, "pdf", Limits())
    assert {p.pid for p in psutil.Process().children(recursive=True)} <= before


def test_a_file_that_is_not_a_picture_is_a_damaged_file_and_says_no_more(tools):
    broken = b"\x89PNG\r\n\x1a\n" + b"Murugan Selvaraj" * 20
    assert refused(broken, tools) == "damaged_file"
    cut = b"\xff\xd8\xff\xe0" + b"Murugan Selvaraj" * 20
    assert refused(cut, tools) == "damaged_file"


def test_the_parent_checks_the_size_a_child_says_a_page_is():
    """The child checks first. The parent does not trust it, so that one that has been taken over
    by a hostile file cannot make the service build an array of any size."""
    from padpp.readers.page_images import _SIZE, _page

    liar = _SIZE.pack(60_000, 60_000) + zlib.compress(b"\x00")
    with pytest.raises(ReadError) as error:
        _page(liar, Limits())
    assert error.value.code == "too_large"


def test_a_pdf_page_over_the_pixel_limit_is_refused_end_to_end():
    """An ordinary page, and a limit that it breaks. The child's own check, the parent's re-check
    and the message cap would each give an error here, so the size check on its own is tested
    below, in the process, where nothing is drawn."""
    with pytest.raises(ReadError) as error:
        render_pages(make("bill_tangedco_scan", 1).data, "pdf", Limits(max_page_pixels=1_000_000))
    assert error.value.code == "too_large"


def never_drawn(monkeypatch):
    import pypdfium2

    def drawn(*args, **kwargs):
        raise AssertionError("a page was drawn that should have been refused first")

    monkeypatch.setattr(pypdfium2.PdfPage, "render", drawn)


def test_a_page_over_the_pixel_limit_is_refused_before_it_is_drawn(monkeypatch):
    """Only the size check on the page can refuse it here: `render` fails the test if called,
    and nothing is packed or sent."""
    from padpp.readers.page_images import _pdf_pages

    data = make("bill_tangedco_scan", 1).data
    never_drawn(monkeypatch)
    pages = _pdf_pages(data, Limits(max_page_pixels=1_000_000), None)
    with pytest.raises(ReadError) as error:
        next(pages)
    assert error.value.code == "too_large"


def test_a_pdf_of_too_many_pages_is_refused_before_any_is_drawn(monkeypatch):
    from padpp.readers.page_images import _pdf_pages

    one = make("bill_tangedco_scan", 1).data
    many = joined(*[(one, [0])] * 31)
    never_drawn(monkeypatch)
    pages = _pdf_pages(many, Limits(), None)
    with pytest.raises(ReadError) as error:
        next(pages)
    assert error.value.code == "too_many_pages"


def test_the_pages_held_at_once_have_a_total_budget():
    """Each page is within the size limit, and thirty of them together are not."""
    deed = make("deed_multi_scan", 1).data  # five pages of about 4.5 MB each, packed
    pages = render_pages(deed, "pdf", Limits(max_drawn_bytes=30_000_000))
    assert len(pages) == 5
    with pytest.raises(ReadError) as error:
        render_pages(deed, "pdf", Limits(max_drawn_bytes=10_000_000))
    assert error.value.code == "too_large"


def test_the_default_budget_holds_thirty_ordinary_pages_and_is_far_below_a_memory_problem():
    limits = Limits()
    one_scan_page = len(render_pages(make("bill_tangedco_scan", 1).data, "pdf", limits)[0].packed)
    assert 30 * one_scan_page < limits.max_drawn_bytes < 400 * 2**20


class Scripted:
    """Stands in for the watch on the child: it hands over these messages, one at a time."""

    def __init__(self, *messages: bytes):
        self.messages = list(messages)

    def message(self, pipe, longest):
        return self.messages.pop(0)


def test_a_child_that_sends_fewer_pages_than_were_asked_for_is_a_damaged_file():
    from padpp.readers.page_images import _END, _PAGE, _SIZE, _collect

    one = _PAGE + _SIZE.pack(2, 2) + zlib.compress(b"\x00" * 4)
    assert len(_collect(Scripted(one, one, _END), None, Limits(), expected=2)) == 2
    with pytest.raises(ReadError) as error:
        _collect(Scripted(one, _END), None, Limits(), expected=2)
    assert error.value.code == "damaged_file"
    assert error.value.__cause__ is None


def test_a_picture_must_give_one_page(tools):
    from padpp.readers.page_images import _END, _collect

    with pytest.raises(ReadError) as error:
        _collect(Scripted(_END), None, Limits(), expected=1)
    assert error.value.code == "damaged_file"
