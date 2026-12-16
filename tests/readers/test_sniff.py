"""What sniff makes of text with no delimiter in it: a one-column CSV, a web page, or neither."""

import pytest

from padpp.readers.sniff import sniff

PAGE_WITHOUT_A_COMMA = (
    "<html>\n<body>\n<h1>GOVERNMENT OF KARNATAKA</h1>\n<p>NOTIFICATION</p>\n"
    "<p>Subject: Revision of registration fee</p>\n</body>\n</html>\n"
)


@pytest.mark.parametrize(
    "text",
    [
        PAGE_WITHOUT_A_COMMA,
        "<!DOCTYPE html>\n<html>\n<body>\n<p>One</p>\n<p>Two</p>\n</body>\n</html>\n",
        "<!doctype html><title>Circular</title><p>Text</p>",
        "﻿<HTML>\n<BODY>\n<P>Upper case tags</P>\n</BODY>\n</HTML>\n",
        "  \n\t<html lang='en'>\n<p>Whitespace first</p>\n<p>Then a page</p>\n</html>",
    ],
)
def test_a_web_page_is_never_a_csv(text):
    assert sniff(text.encode("utf-8")) != "csv"


@pytest.mark.parametrize(
    "text",
    [
        # Prose with no comma on any line is not a table.
        "SALE DEED\nThis Deed of Sale is executed on 10-10-2026\nBY Ramasamy of Coimbatore\n",
        "The meeting was held on Monday\nAll members were present\nThe minutes were read\n",
        "Dear Sir\nPlease find the notice attached\nThank you\n",
        # A heading and one row only: too little to call a table.
        "Notes\ncall back on Friday\n",
        # Lines that are not short are not cells.
        "Notes\n" + "x" * 300 + "\nsecond\n",
    ],
)
def test_plain_prose_with_no_delimiter_is_not_a_table(text):
    assert sniff(text.encode("utf-8")) is None


@pytest.mark.parametrize(
    "text",
    [
        "Notes\ncall Murugan Selvaraj on 90000 00012\nMeter replaced in June\n",
        "customer_name\nRavi Kumar\nAsha Devi\nMuthu\n",
        "﻿City\r\nMadurai\r\nErode\r\nSalem\r\n",
    ],
)
def test_a_heading_row_with_data_rows_is_a_one_column_csv(text):
    assert sniff(text.encode("utf-8")) == "csv"


def test_a_csv_with_delimiters_is_still_a_csv():
    assert sniff(b"name,city\nRavi,Madurai\nAsha,Erode\n") == "csv"
    assert sniff(b"name;city\r\nRavi;Madurai\r\n") == "csv"


def test_json_is_still_json():
    assert sniff(b'{"a": 1}') == "json"
