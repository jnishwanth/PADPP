"""A TIFF of several pages is read page by page, as a scanner or a fax program makes it.

Each frame goes through the same picture path as a PNG: the limits on dots, pages and bytes, and
OCR as a scanned page. The tests that read words need the OCR models.
"""

import io
from dataclasses import replace

import pytest
from PIL import Image

from padpp.readers.base import ReadError
from padpp.readers.document import read_document
from padpp.readers.limits import Limits
from padpp.readers.page_images import render_pages
from padpp.readers.sniff import sniff
from synthetic.generate import make
from tests.helpers import as_image
from tests.readers.test_scans import SAID, Flaky, with_engine


def tiff_of(*pictures: Image.Image, **options) -> bytes:
    file = io.BytesIO()
    first, *rest = pictures
    first.save(file, "TIFF", save_all=True, append_images=rest, **options)
    return file.getvalue()


def blank(size=(60, 80), colour=255) -> Image.Image:
    return Image.new("L", size, colour)


def page_picture(template: str, seed: int = 1) -> Image.Image:
    return Image.open(io.BytesIO(as_image(make(template, seed), "PNG").data)).convert("L")


def test_a_tiff_is_sniffed_by_its_first_bytes():
    assert sniff(tiff_of(blank())) == "tiff"
    assert sniff(tiff_of(blank(), blank())) == "tiff"
    assert sniff(b"MM\x00*" + b"\x00" * 20) == "tiff"  # the other byte order
    assert sniff(b"II*\x00" + b"\x00" * 20) == "tiff"


def test_every_frame_of_a_tiff_is_a_page_image():
    pages = render_pages(
        tiff_of(blank((60, 80)), blank((70, 90), 0), blank((50, 40))), "tiff", Limits()
    )
    assert [(p.width, p.height) for p in pages] == [(60, 80), (70, 90), (50, 40)]
    assert pages[0].pixels().min() == 255 and pages[1].pixels().max() == 0


def test_a_single_page_tiff_is_one_page():
    assert len(render_pages(tiff_of(blank()), "tiff", Limits())) == 1


def test_the_frames_are_drawn_whatever_their_colour_mode():
    colour = Image.new("RGB", (60, 80), (255, 0, 0))
    bilevel = Image.new("1", (60, 80), 1)
    pages = render_pages(tiff_of(colour, bilevel), "tiff", Limits())
    assert [(p.width, p.height) for p in pages] == [(60, 80), (60, 80)]
    assert pages[1].pixels().min() == 255


def test_a_png_is_still_one_page_even_when_it_holds_a_second_frame():
    file = io.BytesIO()
    blank().save(file, "GIF", save_all=True, append_images=[blank(colour=0)])
    assert len(render_pages(file.getvalue(), "jpg", Limits())) == 1


# ---- The limits, as for any picture ----


def test_a_tiff_of_more_pages_than_the_limit_is_refused_before_any_is_drawn(tools):
    data = tiff_of(*[blank((20, 20)) for _ in range(5)])
    with pytest.raises(ReadError) as error:
        read_document(data, replace(tools, limits=Limits(max_pages=4)))
    assert error.value.code == "too_many_pages"
    assert len(render_pages(data, "tiff", Limits(max_pages=5))) == 5


def test_thirty_one_frames_are_refused_with_the_normal_limit(tools):
    with pytest.raises(ReadError) as error:
        read_document(tiff_of(*[blank((8, 8)) for _ in range(31)]), tools)
    assert error.value.code == "too_many_pages"


def test_a_frame_with_too_many_dots_is_refused_and_so_is_a_later_one(tools):
    small = replace(tools, limits=Limits(max_page_pixels=10_000))
    for data in (tiff_of(blank((200, 100))), tiff_of(blank((50, 50)), blank((200, 100)))):
        with pytest.raises(ReadError) as error:
            read_document(data, small)
        assert error.value.code == "too_large"


def test_the_pages_of_a_tiff_share_the_byte_budget(tools):
    noise = Image.frombytes("L", (300, 300), __import__("os").urandom(300 * 300))
    data = tiff_of(*[noise] * 4)
    with pytest.raises(ReadError) as error:
        read_document(data, replace(tools, limits=Limits(max_drawn_bytes=150_000)))
    assert error.value.code == "too_large"


def test_a_damaged_tiff_is_refused_with_a_code_and_nothing_else(tools):
    data = tiff_of(blank(), blank())
    for broken in (data[:40], data[:8] + b"\xff" * 100):
        with pytest.raises(ReadError) as error:
            read_document(b"II*\x00" + broken[4:], tools)
        assert error.value.code == "damaged_file" and error.value.__cause__ is None


def test_without_an_ocr_engine_a_tiff_is_unsupported(tools):
    with pytest.raises(ReadError) as error:
        read_document(tiff_of(blank(), blank()), with_engine(tools, None))
    assert error.value.code == "unsupported_type"


def test_each_frame_goes_to_ocr_as_a_scanned_page_and_is_numbered(tools):
    engine = Flaky(fails=0)
    doc = read_document(tiff_of(blank((600, 800)), blank((600, 800))), with_engine(tools, engine))
    assert [p.number for p in doc.pages] == [1, 2]
    assert engine.calls == 2 and all(p.text.split() == SAID for p in doc.pages)


# ---- Real OCR, with the models (skipped without them) ----


def test_a_two_page_tiff_is_read_at_both_pages(tools):
    first, second = make("bill_tangedco_scan", 1), make("bill_tangedco_scan", 2)
    data = tiff_of(page_picture("bill_tangedco_scan", 1), page_picture("bill_tangedco_scan", 2))
    doc = read_document(data, tools)
    assert [p.number for p in doc.pages] == [1, 2]
    assert all(p.is_scan and len(p.text) > 200 for p in doc.pages)
    assert first.truth.fields["consumer_number"] in doc.pages[0].text
    assert second.truth.fields["consumer_number"] in doc.pages[1].text
