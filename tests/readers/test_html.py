"""A web page is read into text with the standard library, and nothing is fetched."""

import socket
from dataclasses import replace

import pytest

from padpp.readers.base import ReadError
from padpp.readers.document import read_document
from padpp.readers.limits import Limits
from padpp.readers.sniff import sniff


def page(body: str, head: str = "") -> bytes:
    return f"<!DOCTYPE html>\n<html><head>{head}</head><body>{body}</body></html>".encode()


def text_of(html: bytes, tools) -> str:
    return read_document(html, tools).text


def test_html_is_sniffed_by_its_content():
    assert sniff(page("<p>A</p>")) == "html"
    assert sniff(b"\xef\xbb\xbf  \n<HTML><p>A</p></HTML>") == "html"


def test_a_page_with_no_comma_on_any_line_is_html_not_a_table(tools):
    doc = read_document(
        b"<html>\n<body>\n<h1>NOTIFICATION</h1>\n<p>No. RD 1 Dated 05-11-2026</p>\n</body>\n</html>\n",
        tools,
    )
    assert doc.table is None
    assert doc.text == "NOTIFICATION\nNo. RD 1 Dated 05-11-2026"


def test_blocks_become_lines_and_a_line_keeps_its_inline_words(tools):
    html = page("<h1>Title</h1><p>One <b>bold</b> and <a href='x'>a link</a>.</p><div>Two</div>")
    assert text_of(html, tools) == "Title\nOne bold and a link.\nTwo"


def test_a_break_and_list_items_and_table_rows_are_lines(tools):
    html = page(
        "<p>Line one<br>Line two</p><ul><li>First</li><li>Second</li></ul>"
        "<table><tr><th>Item</th><th>Fee</th></tr><tr><td>Deed</td><td>Rs 500</td></tr></table>"
    )
    lines = text_of(html, tools).splitlines()
    assert lines[:4] == ["Line one", "Line two", "First", "Second"]
    assert lines[4].split() == ["Item", "Fee"] and lines[5].split() == ["Deed", "Rs", "500"]
    assert "Item" in lines[4] and "   " in lines[4]  # cells are told apart


def test_script_style_comment_and_head_title_are_dropped(tools):
    html = page(
        "<script>var secret = 'SCRIPTWORD'; document.write('<p>WRITTEN</p>');</script>"
        "<style>p { content: 'STYLEWORD'; }</style><!-- COMMENTWORD -->"
        "<noscript>NOSCRIPTWORD</noscript><p>Visible text</p>",
        head="<title>TITLEWORD</title><script>HEADSCRIPT</script>",
    )
    assert text_of(html, tools) == "Visible text"


def test_an_unclosed_head_does_not_hide_the_body(tools):
    html = b"<html><head><title>T</title><body><p>Shown</p></body></html>"
    assert text_of(html, tools) == "Shown"


def test_entities_are_decoded(tools):
    html = page("<p>Fees &amp; charges&nbsp;&#8377;500 &lt;max&gt; &copy; &#x41;</p>")
    assert text_of(html, tools) == "Fees & charges ₹500 <max> © A"


def test_whitespace_is_squeezed_inside_a_line(tools):
    assert text_of(page("<p>  a \n\t b   c </p>\n\n\n<p>d</p>"), tools) == "a b c\nd"


def test_the_words_have_positions_in_the_text(tools):
    [page_one] = read_document(page("<p>Alpha beta</p><p>Gamma</p>"), tools).pages
    assert [(w.text, page_one.text[w.start : w.end]) for w in page_one.words] == [
        ("Alpha", "Alpha"),
        ("beta", "beta"),
        ("Gamma", "Gamma"),
    ]
    assert not page_one.is_scan


def test_nothing_is_fetched_and_no_entity_is_expanded(tools, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the network was used")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    html = (
        b'<!DOCTYPE html [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>\n<html><head>'
        b'<link rel="stylesheet" href="http://example.invalid/a.css">'
        b'<script src="http://example.invalid/a.js"></script></head><body>'
        b'<img src="http://example.invalid/a.png" alt="ALTWORD"><iframe src="file:///etc/passwd">'
        b"</iframe><p>Read &xxe; only this</p></body></html>"
    )
    text = text_of(html, tools)
    assert "root:" not in text and "ALTWORD" not in text
    assert "Read" in text and "only this" in text


def test_a_page_with_no_words_is_an_empty_document(tools):
    with pytest.raises(ReadError) as error:
        read_document(page("<script>x</script><p>   </p>"), tools)
    assert error.value.code == "empty_document"


def test_the_byte_limit_still_applies(tools):
    small = replace(tools, limits=Limits(max_bytes=100))
    with pytest.raises(ReadError) as error:
        read_document(page("<p>" + "word " * 100 + "</p>"), small)
    assert error.value.code == "too_large"


def test_a_page_whose_text_is_past_the_text_limit_is_refused(tools):
    small = replace(tools, limits=Limits(max_pages=1, max_page_chars=1_000))
    with pytest.raises(ReadError) as error:
        read_document(page("<p>" + "word " * 1_000 + "</p>"), small)
    assert error.value.code == "too_large"
    assert text_of(page("<p>short</p>"), small) == "short"


def test_a_page_of_many_nested_and_unclosed_tags_is_read_or_refused_quickly(tools):
    import time

    started = time.monotonic()
    evil = page("<div>" * 200_000 + "<p>deep" + "<" * 100_000 + "</p>")
    try:
        read_document(evil, tools)
    except ReadError as error:
        assert error.code in {"too_large", "damaged_file", "empty_document"}
    assert time.monotonic() - started < 10
