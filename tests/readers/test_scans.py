"""Scans and photos are read by OCR: the pages that have no text layer, and pictures.

The OCR engine is the one chosen in config/tools.yaml, so these tests read real pictures. The
fake engines stand in only to count tries and calls.
"""

import io
import logging
import socket
from dataclasses import replace

import numpy as np
import pytest
from PIL import Image

from padpp.models import Page
from padpp.readers.base import PageWords, RawWord, ReadError
from padpp.readers.document import Tools, read_document
from padpp.readers.limits import Limits
from synthetic.generate import make
from tests.helpers import as_image, joined


def as_png(sample, turn: int = 0, tilt: float = 0) -> bytes:
    return as_image(sample, "PNG", turn=turn, tilt=tilt).data


@pytest.fixture
def waits() -> list[float]:
    return []


# ---- Reading real pictures ----


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_turned_pages_are_read(turn, tools):
    s = make("bill_tangedco_scan", 1)
    text = read_document(as_png(s, turn=turn), tools).text
    assert s.truth.fields["consumer_number"] in text
    # Read along its lines, not down them: a label and its value are on the same line.
    due = next(line for line in text.splitlines() if "Due date" in line)
    assert due.split()[-1] == "27-09-2026"


@pytest.mark.parametrize("tilt", [-4, 4])
def test_tilted_pages_are_read(tilt, tools):
    s = make("bill_tangedco_scan", 1)
    assert s.truth.fields["consumer_number"] in read_document(as_png(s, tilt=tilt), tools).text


def test_a_jpeg_is_read_as_well(tools):
    s = make("bill_tangedco_scan", 1)
    jpeg = as_image(s, "JPEG").data
    assert s.truth.fields["consumer_number"] in read_document(jpeg, tools).text


def test_mixed_pdf_reads_every_page(tools):
    typed, scanned = make("deed_simple", 1), make("bill_tangedco_scan", 1)
    doc = read_document(joined((typed.data, [0]), (scanned.data, [0])), tools)
    assert [p.is_scan for p in doc.pages] == [False, True]
    assert all(len(p.text) > 200 for p in doc.pages)


def test_a_scanned_pdf_is_read_at_every_page(tools):
    deed = make("deed_multi_scan", 1)
    doc = read_document(deed.data, tools)
    assert [p.number for p in doc.pages] == [1, 2, 3, 4, 5]
    assert all(p.is_scan and len(p.text) > 200 for p in doc.pages)


def test_word_positions_are_kept(tools):
    page = read_document(make("bill_tangedco_scan", 1).data, tools).pages[0]
    assert page.words
    assert all(page.text[w.start : w.end] == w.text and w.box[2] > w.box[0] for w in page.words)
    assert all(0 <= w.confidence <= 1 for w in page.words)


def test_a_page_with_nothing_on_it_is_an_empty_scanned_page(tools):
    blank = io.BytesIO()
    Image.new("L", (1200, 1600), 255).save(blank, "PNG")
    doc = read_document(blank.getvalue(), tools)
    assert [(p.is_scan, p.text, p.words) for p in doc.pages] == [(True, "", [])]


# ---- When the engine fails ----


SAID = ["alpha", "bravo", "charlie", "delta", "echo"]


class Flaky:
    """Fails this many times, then reads a page of three words."""

    name = "flaky"
    languages = frozenset({"en"})

    def __init__(self, fails: int):
        self.fails, self.calls = fails, 0

    def read_words(self, image, language):
        self.calls += 1
        if self.calls <= self.fails:
            raise RuntimeError("Murugan Selvaraj 3841 2753 5946")
        # Enough letters to be a page with text, which is how few a page needs to be kept.
        words = [RawWord(t, (10 + 90 * i, 10, 90 + 90 * i, 30), 0.99) for i, t in enumerate(SAID)]
        return PageWords(float(image.shape[1]), float(image.shape[0]), words)


def with_engine(tools, engine) -> Tools:
    return replace(tools, ocr_engine=engine)


def one_page_picture() -> bytes:
    file = io.BytesIO()
    Image.new("L", (600, 800), 255).save(file, "PNG")
    return file.getvalue()


def test_ocr_failure_is_retried(tools, waits):
    engine = Flaky(fails=2)
    doc = read_document(one_page_picture(), with_engine(tools, engine), waits.append)
    assert doc.text.split() == SAID and engine.calls == 3
    assert len(waits) == 2 and 0 < waits[0] < waits[1]


def test_ocr_that_keeps_failing_is_given_up_with_a_code_and_nothing_else(tools, waits):
    engine = Flaky(fails=99)
    with pytest.raises(ReadError) as error:
        read_document(one_page_picture(), with_engine(tools, engine), waits.append)
    assert error.value.code == "ocr_failed" and engine.calls == 3
    assert "Murugan" not in repr(error.value) and error.value.__cause__ is None
    assert error.value.__suppress_context__
    assert len(waits) == 2 and 0 < waits[0] < waits[1]


def test_a_language_the_engine_lacks_is_refused_and_not_retried(tools, waits):
    class OnlyEnglish(Flaky):
        def read_words(self, image, language):
            self.calls += 1
            raise ReadError("unsupported_language")

    engine = OnlyEnglish(fails=0)
    with pytest.raises(ReadError) as error:
        read_document(one_page_picture(), with_engine(tools, engine), waits.append)
    assert error.value.code == "unsupported_language" and engine.calls == 1 and waits == []


def test_unsupported_language_is_refused(tools):
    image = np.full((200, 600), 255, np.uint8)
    with pytest.raises(ReadError) as error:
        tools.ocr_engine.read_words(image, "xx")
    assert error.value.code == "unsupported_language"
    assert "en" in tools.ocr_engine.languages


def test_without_an_engine_a_scanned_page_stays_unread(tools):
    doc = read_document(make("bill_tangedco_scan", 1).data, with_engine(tools, None))
    assert [(p.is_scan, p.text, p.words) for p in doc.pages] == [(True, "", [])]
    with pytest.raises(ReadError) as error:
        read_document(as_png(make("bill_tangedco_scan", 1)), with_engine(tools, None))
    assert error.value.code == "unsupported_type"


def test_only_the_pages_without_text_go_to_ocr(tools, waits):
    engine = Flaky(fails=0)
    typed, scanned = make("deed_simple", 1), make("bill_tangedco_scan", 1)
    doc = read_document(
        joined((typed.data, [0, 1]), (scanned.data, [0])), with_engine(tools, engine), waits.append
    )
    assert engine.calls == 1 and [p.is_scan for p in doc.pages] == [False, False, True]


# ---- Nothing personal leaves, and nothing is fetched ----


def test_ocr_prints_and_logs_nothing(tools, capfd, caplog):
    caplog.set_level(logging.DEBUG)
    scan = make("bill_tangedco_scan", 1)
    text = read_document(scan.data, tools).text
    assert scan.truth.fields["consumer_number"] in text
    out, err = capfd.readouterr()
    assert (out, err) == ("", "")
    assert caplog.records == []


def test_ocr_makes_no_network_connection(tools, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("OCR tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    scan = make("bill_tangedco_scan", 2)
    assert scan.truth.fields["consumer_number"] in read_document(scan.data, tools).text


def test_a_read_page_is_a_page(tools):
    page = read_document(make("bill_tangedco_scan", 1).data, tools).pages[0]
    assert isinstance(page, Page) and page.language == "en" and page.number == 1


@pytest.mark.parametrize("library", ["RapidOCR", "rapidocr", "onnxruntime"])
def test_what_an_ocr_library_logs_is_never_shown(library, tools, capfd, caplog):
    """Whatever the OCR libraries say about what they read or where their files are, it goes
    nowhere. This holds even if the engine's own log setting is ignored."""
    caplog.set_level(logging.DEBUG)
    logging.getLogger(library).warning("read Murugan Selvaraj from /home/murugan/bill.png")
    logging.getLogger(library).error("read Murugan Selvaraj")
    assert capfd.readouterr() == ("", "")
    assert caplog.records == []


# ---- Pictures that are not 8-bit grey ----


def sixteen_bit_png(sample) -> bytes:
    """The scanned bill as a PNG with 16 bits for each dot, as a scanner or a camera saves it.
    Pillow opens such a picture as I;16, whose dots run to 65,535."""
    import pypdfium2

    shot = pypdfium2.PdfDocument(sample.data)[0].render(scale=200 / 72, grayscale=True)
    grey = shot.to_numpy()
    deep = grey.reshape(grey.shape[:2]).astype(np.uint32) * 257  # 255 * 257 = 65,535
    file = io.BytesIO()
    Image.fromarray(deep.astype(np.uint16)).save(file, "PNG")
    return file.getvalue()


def test_a_16_bit_grey_picture_is_read_not_taken_for_a_blank_page(tools):
    s = make("bill_tangedco_scan", 1)
    picture = sixteen_bit_png(s)
    assert Image.open(io.BytesIO(picture)).mode == "I;16"  # it really is opened as this
    assert s.truth.fields["consumer_number"] in read_document(picture, tools).text


def test_a_16_bit_picture_reaches_the_reader_with_its_dark_and_light_kept():
    from padpp.readers.page_images import _picture

    arr = np.zeros((20, 30), np.uint16)
    arr[:, 10:20] = 20000  # a mid grey, out of 65,535
    arr[:, 20:] = 65535  # white
    file = io.BytesIO()
    Image.fromarray(arr).save(file, "PNG")
    grey = _picture(file.getvalue(), Limits())
    assert grey.dtype == np.uint8
    assert (grey[0, 0], grey[0, 29]) == (0, 255) and abs(int(grey[0, 15]) - 78) <= 1


@pytest.mark.parametrize("mode", ["I", "F"])
def test_deeper_and_floating_point_pictures_are_stretched_to_8_bits(mode):
    from padpp.readers.page_images import _grey

    values = np.array([[0, 500, 1000]], np.int32 if mode == "I" else np.float32)
    grey = np.asarray(_grey(Image.fromarray(values, mode)))
    assert grey.tolist() == [[0, 127, 255]] or grey.tolist() == [[0, 128, 255]]


def test_a_flat_deep_picture_does_not_divide_by_zero():
    from padpp.readers.page_images import _grey

    flat = Image.fromarray(np.full((3, 3), 700, np.int32), "I")
    assert set(np.asarray(_grey(flat)).ravel()) == {255}


def test_a_page_is_shrunk_to_at_most_a4_at_300_dpi_before_the_engine_sees_it(waits):
    from padpp.readers.image_prep import A4_AT_300_DPI
    from padpp.readers.ocr import read_scan_page

    seen = []

    class Watching(Flaky):
        def read_words(self, image, language):
            seen.append(image.shape[0] * image.shape[1])
            return super().read_words(image, language)

    big = np.full((7071, 5657), 255, np.uint8)
    read_scan_page(big, 1, Watching(fails=0), waits.append, clean_up=False)
    assert seen and max(seen) <= A4_AT_300_DPI
