"""read_document: a file of bytes becomes pages of text, or a clear code."""

import io
import json
import subprocess
import sys
from dataclasses import replace

import docx
import pytest
from reportlab.lib import pdfencrypt
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from padpp.readers.base import ReadError
from padpp.readers.document import Limits, Tools, read_document
from padpp.readers.pdf_pdfplumber import Reader as PdfplumberReader
from padpp.readers.sniff import sniff
from synthetic.generate import make
from tests.helpers import as_docx, digital, pdf_of, table_as
from tests.readers.fakes import Fine, ThirtyOnePages

# ---- Files to feed it ----


def locked_pdf() -> bytes:
    file = io.BytesIO()
    canvas = Canvas(file, pagesize=A4, encrypt=pdfencrypt.StandardEncryption("not-the-password"))
    canvas.drawString(60, 700, "A page with enough words that it is not blank")
    canvas.save()
    return file.getvalue()


def pdf_with_pages(count: int) -> bytes:
    file = io.BytesIO()
    canvas = Canvas(file, pagesize=A4)
    for number in range(count):
        canvas.drawString(60, 700, f"Page {number} has enough words to count as text")
        canvas.showPage()
    canvas.save()
    return file.getvalue()


def docx_with_table(*cells: str) -> bytes:
    document = docx.Document()
    document.add_paragraph("Before the table")
    table = document.add_table(rows=1, cols=len(cells))
    for cell, words in zip(table.rows[0].cells, cells, strict=True):
        cell.text = words
    document.add_paragraph("After the table")
    file = io.BytesIO()
    document.save(file)
    return file.getvalue()


# ---- What goes wrong ----


@pytest.mark.parametrize(
    "data,code",
    [
        (b"", "empty_document"),
        (b"%PDF-1.7 broken", "damaged_file"),
        (b"MZ\x90\x00", "unsupported_type"),
        (locked_pdf(), "password_protected"),
        (pdf_with_pages(31), "too_many_pages"),
    ],
)
def test_bad_files_get_a_clear_code(data, code, tools):
    with pytest.raises(ReadError) as e:
        read_document(data, tools)
    assert e.value.code == code and str(e.value) == code


def test_the_page_limit_is_exactly_thirty(tools):
    assert len(read_document(pdf_with_pages(30), tools).pages) == 30


def test_a_file_over_the_size_limit_is_refused_before_it_is_read(tools):
    small = replace(tools, limits=Limits(max_bytes=1000, max_pages=30, max_unpacked_bytes=10**8))
    with pytest.raises(ReadError) as e:
        read_document(pdf_with_pages(1), small)
    assert str(e.value) == "too_large"


def test_a_pdf_that_breaks_the_reader_gives_no_detail_of_it(tools):
    # The library's own message may quote the document, so it must not travel with the error.
    data = pdf_of("A page with enough words that it is not blank")
    with pytest.raises(ReadError) as e:
        read_document(data[: len(data) // 2], tools)
    assert str(e.value) == "damaged_file"
    # Nothing chained: the error is made in the parent from a code, so it has no context at all.
    assert e.value.__cause__ is None
    assert e.value.__context__ is None or e.value.__suppress_context__


def test_a_word_file_that_is_not_a_zip_is_damaged(tools):
    with pytest.raises(ReadError) as e:
        read_document(b"PK\x03\x04 and then nothing useful", tools)
    assert str(e.value) == "damaged_file"


def test_a_word_file_that_unpacks_to_too_much_is_refused(tools):
    tight = replace(tools, limits=Limits(max_bytes=10**7, max_pages=30, max_unpacked_bytes=1000))
    with pytest.raises(ReadError) as e:
        read_document(docx_with_table("Murugan Selvaraj"), tight)
    assert str(e.value) == "damaged_file"


def test_a_word_file_with_no_words_is_empty(tools):
    file = io.BytesIO()
    docx.Document().save(file)
    with pytest.raises(ReadError) as e:
        read_document(file.getvalue(), tools)
    assert str(e.value) == "empty_document"


# ---- What each type is ----


def test_sniff_goes_by_the_content_not_the_name():
    spreadsheet = table_as(make("table_customers", 1), "xlsx").data
    assert sniff(digital("bill_bescom", 1).data) == "pdf"
    assert sniff(docx_with_table("a")) == "docx"
    assert sniff(spreadsheet) == "xlsx"
    assert sniff(b"\x89PNG\r\n\x1a\n" + b"0" * 20) == "png"
    assert sniff(b"\xff\xd8\xff\xe0" + b"0" * 20) == "jpg"
    assert sniff(b'[{"name": "a"}]') == "json"
    assert sniff(b"\xef\xbb\xbf" + b'{"name": "a"}') == "json"
    assert sniff(b"name,city\nRavi,Madurai\nAsha,Erode\n") == "csv"
    assert sniff(b"name;city\r\nRavi;Madurai\r\n") == "csv"
    # Begins like a Word or Excel file but is not a zip: read_document calls that damaged.
    assert sniff(b"PK\x03\x04" + b"0" * 30) == "zip"


def test_a_one_column_csv_is_a_table(tools):
    data = b"Notes\ncall Murugan Selvaraj on 90000 00012\nMeter replaced in June\n"
    assert sniff(data) == "csv"
    table = read_document(data, tools).table
    assert table.columns == ["Notes"] and len(table.rows) == 2


@pytest.mark.parametrize(
    "data",
    [
        b"One line is not a table\n",
        b"A long line, with commas, is prose.\nAnother one, here too.\n",
        b"x" * 300 + b"\nsecond\n",
        b"MZ\x90\x00 an executable",
        b"Just a sentence, with a comma, and nothing else.",
        b"{not json",
        b"\x00\x01\x02\x03",
    ],
)
def test_sniff_does_not_guess(data):
    assert sniff(data) is None


def test_pictures_are_unsupported_when_no_ocr_engine_is_set(tools):
    # With an engine set, a picture is read (tests/readers/test_scans.py).
    for data in (b"\x89PNG\r\n\x1a\n" + b"0" * 20, b"\xff\xd8\xff\xe0" + b"0" * 20):
        with pytest.raises(ReadError) as e:
            read_document(data, replace(tools, ocr_engine=None))
        assert str(e.value) == "unsupported_type"


# ---- What is read ----


def test_docx_tables_are_read(tools):
    assert "Murugan Selvaraj" in read_document(docx_with_table("Murugan Selvaraj"), tools).text


def test_docx_text_keeps_its_order_and_gives_each_cell_its_own_column(tools):
    text = read_document(docx_with_table("Account ID", "0000200432"), tools).text
    assert text.index("Before") < text.index("Account ID") < text.index("After")
    assert "Account ID   0000200432" in text


def test_docx_words_can_be_found_by_their_offsets(tools):
    page = read_document(docx_with_table("Murugan Selvaraj"), tools).pages[0]
    assert [page.text[w.start : w.end] for w in page.words] == [w.text for w in page.words]
    assert "Selvaraj" in [w.text for w in page.words]
    assert not page.is_scan


def test_a_word_file_made_from_a_deed_is_read(tools):
    sample = as_docx(digital("deed_simple", 1))
    text = read_document(sample.data, tools).text
    assert sample.truth.fields["sellers.0.name"] in text


def test_a_bill_is_read_with_labels_and_values_on_one_line(tools):
    sample = digital("bill_tangedco", 1)
    document = read_document(sample.data, tools)
    assert len(document.pages) == 1 and not document.pages[0].is_scan
    # The Due date label sits in the right-hand box, after the Phase box on the same row.
    due = next(line for line in document.text.splitlines() if "Due date" in line)
    assert due.split()[-1] == "03-10-2026"
    assert sample.truth.fields["consumer_name"] in document.text


def test_every_page_of_a_deed_is_read_and_numbered(tools):
    document = read_document(digital("deed_simple", 1).data, tools)
    assert [p.number for p in document.pages] == [1, 2, 3]
    assert "WITNESSES" in document.pages[2].text


def test_page_words_point_to_their_text(tools):
    page = read_document(digital("bill_bescom", 1).data, tools).pages[0]
    assert all(page.text[w.start : w.end] == w.text for w in page.words)
    assert all(w.confidence == 1.0 and w.box[2] > w.box[0] for w in page.words)


def test_a_page_with_almost_no_text_is_marked_as_a_scan(tools):
    # Without OCR, a page with no text layer stays unread. With it, tests/readers/test_scans.py.
    tools = replace(tools, ocr_engine=None)
    short = read_document(pdf_of("Sheet 3"), tools)
    assert [(p.is_scan, p.text, p.words) for p in short.pages] == [(True, "", [])]


def test_a_picture_only_page_is_a_scan(tools):
    # Without OCR, a page with no text layer stays unread. With it, tests/readers/test_scans.py.
    tools = replace(tools, ocr_engine=None)
    document = read_document(make("bill_tangedco_scan", 1).data, tools)
    assert all(p.is_scan and p.text == "" for p in document.pages)


def test_the_text_is_the_pages_one_after_the_other(tools):
    document = read_document(pdf_with_pages(2), tools)
    assert document.text == "\n\n".join(p.text for p in document.pages)


def test_json_is_still_json(tools):
    # Guards the order of the checks: a JSON file must not reach the PDF reader. A list of numbers
    # is JSON but no table (an object is a table of one row).
    with pytest.raises(ReadError) as e:
        read_document(json.dumps([1, 2]).encode(), tools)
    assert str(e.value) == "unsupported_type"


# ---- The two page-limit checks overlap on purpose: each needs its own test ----


def test_the_pdf_reader_stops_by_itself_at_the_page_limit():
    # So that a huge file is refused before its words are read, not after.
    with pytest.raises(ReadError) as e:
        PdfplumberReader(max_pages=2).read_words(pdf_with_pages(3))
    assert str(e.value) == "too_many_pages"


def test_read_document_counts_pages_even_if_the_reader_does_not():
    with pytest.raises(ReadError) as e:
        read_document(
            pdf_of("A page with enough words that it is not blank"), Tools(ThirtyOnePages(), None)
        )
    assert str(e.value) == "too_many_pages"


# ---- A small file that holds far too much text ----


def crowded_pdf(lines: int) -> bytes:
    """One page of tiny text, line after line. Compressed, it is a few hundred KB at most."""
    file = io.BytesIO()
    canvas = Canvas(file, pagesize=A4, pageCompression=1)
    text = canvas.beginText(10, 800)
    text.setFont("Helvetica", 1)
    text.setLeading(0.5)
    for number in range(lines):
        text.textLine(f"word{number} word{number}")
    canvas.drawText(text)
    canvas.save()
    return file.getvalue()


_CHILD = """
import resource, sys, time
from pathlib import Path
from padpp.readers.base import ReadError
from padpp.readers.document import load_tools, read_document

tools = load_tools(Path(sys.argv[1]))
data = sys.stdin.buffer.read()
# Only what reading adds is measured: the libraries' own size differs by platform and build
# (a CUDA build of torch alone is about 555 MB on Linux), and is not the file's doing.
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
start = time.perf_counter()
try:
    read_document(data, tools)
    code = "read"
except ReadError as error:
    code = str(error)
grown = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before
print(code, time.perf_counter() - start, grown)
"""


def test_a_small_pdf_with_far_too_much_text_is_refused_quickly_and_cheaply():
    # Run apart from the test process, so that its memory is measured on its own.
    from tests.readers.conftest import CONFIG

    data = crowded_pdf(5_000)  # 32 KB, about 94,000 characters
    run = subprocess.run(
        [sys.executable, "-c", _CHILD, str(CONFIG)], input=data, capture_output=True, check=True
    )
    code, seconds, grown = run.stdout.decode().split()
    # ru_maxrss is in bytes on macOS and in kilobytes on Linux.
    megabytes = float(grown) / (1e6 if sys.platform == "darwin" else 1e3)
    assert code == "too_large"
    assert float(seconds) < 2
    assert megabytes < 200


def test_a_page_just_under_the_text_limit_is_still_read(tools):
    document = read_document(crowded_pdf(400), tools)
    assert len(document.pages) == 1 and document.pages[0].words


def test_the_text_limit_is_counted_by_the_guard_not_only_by_the_reader():
    tools = Tools(Fine(), None, Limits(max_page_chars=100))
    with pytest.raises(ReadError) as e:
        read_document(pdf_of("a line with more than one hundred characters " * 4), tools)
    assert str(e.value) == "too_large"


# ---- What counts as a page with no text layer ----


def test_a_footer_of_punctuation_does_not_stop_a_scan_being_a_scan(tools):
    # Without OCR, a page with no text layer stays unread. With it, tests/readers/test_scans.py.
    tools = replace(tools, ocr_engine=None)
    # Less than 20 letters and digits, though more than 20 characters: a rule line and a page number.
    page = read_document(pdf_of("Page 1 of 3 " + "- " * 20), tools).pages[0]
    assert (page.is_scan, page.text, page.words) == (True, "", [])


def test_twenty_letters_and_digits_make_a_page_with_text(tools):
    # Without OCR, a page with no text layer stays unread. With it, tests/readers/test_scans.py.
    tools = replace(tools, ocr_engine=None)
    assert not read_document(pdf_of("a" * 19 + " 1"), tools).pages[0].is_scan
    assert read_document(pdf_of("a" * 19), tools).pages[0].is_scan
