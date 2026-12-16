"""Tests for the test helpers. A helper that misses a mistake would hide it in every test."""

import functools
import hashlib
import io
import json
import random
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

import openpyxl
import pypdfium2
import pytest
from PIL import Image

from synthetic.common import Truth, rupees
from synthetic.generate import TEMPLATES, make
from tests.acceptance.conftest import (
    assert_error,
    assert_not_on_disk,
    blobs_of,
    cut_out,
    kept_values,
    looks_like_a_secret,
    pieces,
    pieces_only_in,
)
from tests.helpers import (
    as_docx,
    as_image,
    assert_no_pii,
    digital,
    flat_fields,
    joined,
    mask_aadhaar,
    mask_pan,
    page_texts,
    pdf_of,
    readable_text,
    redraw,
    share_right,
    storage_text,
    table_as,
    wrong_fields,
)


def truth_with(kind: str, value: str) -> Truth:
    return Truth(doc_type="", fields={}, pii=[(kind, value)], lookalikes=[])


# ---- assert_no_pii: one value at a time ----

FLAT = "Flat B2, Vaigai Enclave, No. 106/2, Punnagai Street, Melur, Madurai - 625106"


@pytest.mark.parametrize(
    "kind,value,leaks",
    [
        (
            "PERSON",
            "Murugan Selvaraj",
            [
                "Thiru.MuruganSelvaraj,S/o",
                "murugan_bill.pdf",
                "Murugan2026",
                "SELVARAJ M",
                "(Selvaraj)",
            ],
        ),
        ("PERSON", "Jacintha D'Souza", ["DSOUZA", "D’Souza", "J. D'Souza", "jacintha.dsouza@"]),
        ("PERSON", "S. Manimaran", ["MANIMARAN S", "S Mani maran"]),
        ("PERSON", "Vetrivel", ["by Vetrivel.", "VETRIVEL"]),
        (
            "ADDRESS",
            FLAT,
            [FLAT.upper(), FLAT.replace(", ", ",\n"), "Punnagai Street", "VaigaiEnclave"],
        ),
        (
            "ADDRESS",
            "NO. 12/4, MANDOVI LANE, PANAJI - 403001",
            ["Mandovi Lane", "MANDOVILANE", "on Mandovi\nLane, Goa"],
        ),
        ("PLACE", "MELUR", ["Section Melur", "melur,"]),
        ("PINCODE", "625106", ["Madurai-625106", "Madurai625106", "625 106", "PIN 6-2-5-1-0-6"]),
        (
            "AADHAAR",
            "3841 2753 5946",
            [
                "No.384127535946",
                "3841-2753-5946",
                "3841 2753 XXXX",
                "XXXX 2753 5946",
                "XXXX-2753-5946",
                "xx41 2753 5946",
                # A mask that shows the wrong four digits: only the last four may show.
                "XXXX 2753 XXXX",
                "3841 XXXX XXXX",
                "XXXX 2753 5XXX",
                "XX41-XXXX-XXXX",
                "XXXX-2753-XXXX.",
                "XXXX27535XXX",
            ],
        ),
        ("PAN", "OSHDG8235O", ["oshdg 8235 o", "PANOSHDG8235O", "33OSHDG8235O1Z5"]),
        ("GSTIN", "33ODXDU0327H1ZO", ["GSTIN:33 ODXDU0327H 1ZO"]),
        ("IFSC", "ZZZZ0384512", ["zzzz 0384512"]),
        ("PHONE", "90000 00072", ["+91-90000-00072", "9000000072"]),
        ("EMAIL", "v.b.sawant@example.com", ["V.B.Sawant@Example.com"]),
        ("CONSUMER_NO", "0000200432", ["ZB93450000200432", "0000 200 432", "ID0000200432"]),
        ("CONSUMER_NO", "ZB93450000200432", ["ZB 9345 0000200432"]),
        ("CONSUMER_NO", "ZZ83798", ["RRNoZZ83798", "zz-83798"]),
        ("METER_NO", "ZZ2243598", ["MeterZZ2243598"]),
        ("SURVEY_NO", "9780/14C", ["SyNo.9780/14C", "9780-14-c"]),
        ("PLOT_NO", "30-H", ["PlotNo.30-H", "plot 30h,", "30 H."]),
        (
            "AMOUNT",
            "23,02,000",
            ["Rs.23,02,000/-", "₹2302000", '"2302000.00"', ": 2302000,", "Rs2302000", "2,302,000"],
        ),
        ("AMOUNT", "Twenty Three Lakh Two Thousand", ["TWENTY-THREE LAKH TWO THOUSAND"]),
        ("EXTENT", "2,400 Sq. Ft.", ["2400 sqft", "area 2,400", '"2400"', "2,400.00"]),
        ("EXTENT", "7 Acres 23 Guntas", ["7 acres, 23 guntas"]),
        ("NUMBER", "0000 1234 5678", ["000012345678"]),
        ("SOME_NEW_KIND", "KA-01-9999", ["ka019999"]),  # a kind nobody has thought of yet
    ],
)
def test_every_kind_of_leak_is_caught(kind, value, leaks):
    for leak in [value, *leaks]:
        # Also as it looks inside JSON, where a line break is a backslash and the letter n.
        for text in (leak, f"x {leak} y", json.dumps({"a": f"to\n{leak}\nof"})):
            with pytest.raises(AssertionError):
                assert_no_pii(text, truth_with(kind, value))
                pytest.fail(f"missed {value!r} in {text!r}", pytrace=False)


@pytest.mark.parametrize(
    "kind,value,harmless",
    [
        ("PERSON", "Gurmukh Singh Dhaliwal", ["using his own funds", "<PERSON_1>", "G. S. D."]),
        ("PERSON", "Navpreet Kaur Khangura", ["the Kauravas"]),
        ("PERSON", "G. Koteswara Rao", ["Rao"]),  # three letters: too short to search for alone
        ("ADDRESS", FLAT, ["<ADDRESS_1>", "Melur Taluk, Madurai District", "Flat 3, 2nd Street"]),
        ("ADDRESS", "NO. 12/4, MANDOVI LANE, PANAJI - 403001", ["Panaji, Goa", "<ADDRESS_1>"]),
        ("PINCODE", "560066", ["5,600.66", "15600661", "56006", "Rs 56,00,660"]),
        (
            "AADHAAR",
            "3841 2753 5946",
            ["XXXX-XXXX-5946", "XXXX XXXX 5946", "XXXXXXXX5946", "xxxx-xxxx-0000", "<AADHAAR_1>"],
        ),
        ("PAN", "OSHDG8235O", ["XXXXX8235X", "<PAN_1>"]),
        ("PLOT_NO", "30-H", ["aged 30 hereinafter", "130-H", "30 Hours", "30-HJ"]),
        ("SURVEY_NO", "9780/15", ["9780/151", "19780/15"]),
        ("AMOUNT", "872", ["1,872.00", "8,72,000", "ab872f", "12.872", "872.50", "5872", "8721"]),
        ("EXTENT", "872 Sq. Ft.", ["1,872.00", "c872e01b", "87.2", "872.10"]),
        ("EXTENT", "7 Acres 23 Guntas", ["clause 7 and clause 23"]),
        ("PLACE", "MELUR", ["Melurian"]),
    ],
)
def test_harmless_text_raises_no_alarm(kind, value, harmless):
    for text in harmless:
        assert_no_pii(f"x {text} y", truth_with(kind, value))


# ---- assert_no_pii: whole documents ----


@functools.cache
def all_text(template: str, seed: int) -> str:
    sample = make(template, seed)
    if template.startswith("table"):
        sheet = openpyxl.load_workbook(io.BytesIO(sample.data)).active
        return " | ".join(str(v) for row in sheet.values for v in row if v is not None)
    return re.sub(r"\s+", " ", " ".join(page_texts(digital(template, seed).data)))


def cleaned(text: str, truth: Truth) -> str:
    """Every private value swapped for its place in the list, longest first: ‹3›."""
    for n, (_, value) in sorted(enumerate(truth.pii), key=lambda item: -len(item[1][1])):
        text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", f"‹{n}›", text)
    return text


@pytest.mark.parametrize("seed", range(1, 6))
@pytest.mark.parametrize("template", TEMPLATES)
def test_a_cleaned_document_passes_and_one_value_left_in_does_not(template, seed):
    """The real wording of every sample raises no false alarm, and no value slips by in it."""
    truth = make(template, seed).truth
    text = cleaned(all_text(template, seed), truth)

    def with_tokens(text: str) -> str:
        return re.sub(r"‹\d+›", "<HIDDEN_1>", text)

    assert_no_pii(with_tokens(text), truth)
    left_in = 0
    for n, (_, value) in enumerate(truth.pii):
        if f"‹{n}›" not in text:
            continue  # a PIN code is hidden along with the address around it
        left_in += 1
        with pytest.raises(AssertionError):
            assert_no_pii(with_tokens(text.replace(f"‹{n}›", value)), truth)
            pytest.fail(f"missed {value!r}", pytrace=False)
    assert left_in >= len(truth.pii) / 2


# ---- Comparing a result with the truth ----


def result_for(truth: Truth, **changes: object) -> dict:
    """A perfect reply, with some fields changed. Written out by hand, not with the helpers."""
    fields: dict = {}
    for name, value in (truth.fields | changes).items():
        if isinstance(value, Decimal) or name == "consideration_in_words":
            value = f"{value:.2f}"
        elif isinstance(value, date):
            value = value.isoformat()
        elif name.endswith("aadhaar"):
            value = f"XXXX-XXXX-{value[-4:]}"
        *path, last = name.split(".")
        place = fields
        for part, following in zip(path, [*path, last][1:], strict=True):
            empty: list | dict = [] if following.isdigit() else {}
            if isinstance(place, list):
                if len(place) <= int(part):
                    place.append(empty)
                place = place[int(part)]
            else:
                place = place.setdefault(part, empty)
        leaf = {"value": value, "confidence": 0.9, "source": "deterministic", "needs_review": False}
        place.append(leaf) if isinstance(place, list) else place.update({last: leaf})
    return {"extracted_fields": fields}


@pytest.mark.parametrize(
    "template", ["bill_bescom", "bill_tangedco", "deed_simple", "deed_multi_scan"]
)
def test_a_right_result_has_no_wrong_fields(template):
    truth = digital(template, 1).truth
    assert wrong_fields(result_for(truth), truth) == {}
    assert share_right(result_for(truth), truth) == 1


def test_every_single_wrong_field_is_noticed():
    for template in ("bill_bescom", "deed_multi_scan"):
        truth = digital(template, 1).truth
        right = flat_fields(result_for(truth))
        for name in truth.fields:
            for wrong in ("something else", None, 7):
                body = result_for(truth)
                flat_fields(body)[name]["value"] = wrong
                if wrong != right[name]["value"]:
                    assert list(wrong_fields(body, truth)) == [name]


def test_swapped_people_missing_people_and_extra_people_are_noticed():
    truth = digital("deed_multi_scan", 1).truth
    body = result_for(truth)
    body["extracted_fields"]["buyers"].reverse()
    assert "buyers.0.name" in wrong_fields(body, truth, "buyers")
    assert wrong_fields(body, truth, "sellers") == {}

    body = result_for(truth)
    del body["extracted_fields"]["buyers"][2]
    assert "buyers.2.name" in wrong_fields(body, truth)

    body = result_for(truth)
    body["extracted_fields"]["sellers"].append(body["extracted_fields"]["buyers"][0])
    assert "sellers.2.name" in wrong_fields(body, truth, "sellers")


def test_numbers_and_text_are_not_mixed_up():
    """Amounts are text, so no digit is lost. Counts, readings and ages are numbers."""
    truth = digital("bill_bescom", 1).truth
    body = result_for(truth)
    body["extracted_fields"]["units_consumed"]["value"] = str(truth.fields["units_consumed"])
    body["extracted_fields"]["total_amount"]["value"] = float(truth.fields["total_amount"])
    assert set(wrong_fields(body, truth)) == {"units_consumed", "total_amount"}


def test_a_misspelt_field_name_is_an_error():
    truth = digital("deed_simple", 1).truth
    with pytest.raises(ValueError, match="selers"):
        wrong_fields(result_for(truth), truth, "selers")


def test_share_right_counts_only_what_is_printed_or_returned():
    truth = replace(
        digital("bill_tangedco", 1).truth, fields={"a": 1, "b": 2, "c": None, "d": None}
    )
    assert share_right(result_for(truth), truth) == 1
    assert share_right(result_for(truth, b=3), truth) == 1 / 2  # c and d, rightly empty, don't help
    assert share_right(result_for(truth, c=3), truth) == 2 / 3  # but filling one in counts against


def test_masks():
    assert mask_aadhaar("4821 7736 1094") == "XXXX-XXXX-1094"
    assert mask_pan("ABCDE5678F") == "XXXXX5678X"


# ---- Awkward documents ----


def test_redraw_changes_the_words_asked_for():
    seen = " ".join(page_texts(redraw("bill_bescom", 1, {"878.00": "888.00"}).data))
    assert "888.00" in seen and "878.00" not in seen
    old = digital("deed_simple", 1).truth.fields["buyers.0.pan"]
    seen = " ".join(
        page_texts(redraw("deed_simple", 1, {old: "ABCDE1234F"}, add="One more line").data)
    )
    assert "ABCDE1234F" in seen and old not in seen and "One more line" in seen
    with pytest.raises(ValueError, match="nowhere"):
        redraw("bill_bescom", 1, {"is printed nowhere": "x"})


def test_redraw_with_no_change_is_the_same_document():
    for template in (
        "bill_bescom",
        "bill_tangedco",
        "deed_simple",
        "deed_multi_scan",
        "notice_circular",
    ):
        assert redraw(template, 2) == digital(template, 2)


def test_pictures_and_turned_pages():
    sample = digital("bill_tangedco", 1)
    for kind, start in (("PNG", b"\x89PNG"), ("JPEG", b"\xff\xd8")):
        assert as_image(sample, kind).data.startswith(start)
    size = {t: Image.open(io.BytesIO(as_image(sample, turn=t).data)).size for t in (0, 90, 180)}
    assert size[0] == size[180] == size[90][::-1] and size[0][0] < size[0][1]


def test_docx_holds_the_words():
    import docx

    sample = digital("bill_bescom", 1)
    file = docx.Document(io.BytesIO(as_docx(sample).data))
    words = "\n".join(p.text for p in file.paragraphs)
    assert sample.truth.fields["consumer_name"] in words and "Net Payable Amount" in words


def test_joined_takes_the_pages_asked_for():
    deed, bill = digital("deed_multi_scan", 1).data, digital("bill_bescom", 1).data
    pages = page_texts(joined((deed, [0, 4]), (bill, [0])))
    assert len(pages) == 3 and "WITNESSES" in pages[1] and "BESCOM" in pages[2]


@pytest.mark.parametrize("kind", ["csv", "json", "xlsx"])
def test_table_as_keeps_the_rows_and_renames_columns(kind):
    sample = make("table_customers", 1)
    changed = table_as(sample, kind, rename={"Customer Name": "ref1"})
    assert list(changed.truth.fields["columns"])[1] == "ref1"
    name = sample.truth.pii[0][1]
    if kind == "csv":
        lines = changed.data.decode().splitlines()
        assert lines[0].startswith("S.No,ref1,") and name in lines[1]
        assert len(lines) == sample.truth.fields["row_count"] + 1
    elif kind == "json":
        rows = json.loads(changed.data)
        assert rows[0]["ref1"] == name and len(rows) == sample.truth.fields["row_count"]
    else:
        sheet = openpyxl.load_workbook(io.BytesIO(changed.data)).active
        assert [sheet["B1"].value, sheet["B2"].value] == ["ref1", name]


def test_pdf_of_prints_its_lines():
    data = pdf_of("Annual sports day", ("Grahak Kramank", "7700112233"))
    assert len(pypdfium2.PdfDocument(data)) == 1
    assert "Grahak Kramank" in page_texts(data)[0] and "7700112233" in page_texts(data)[0]
    assert rupees(1) == "1.00"


# ---- pieces: what the erasure and encryption checks search for ----


@pytest.mark.parametrize(
    "length,count", [(31, 0), (32, 1), (33, 1), (1024, 1), (1055, 1), (1056, 2)]
)
def test_a_blob_of_exactly_one_piece_gives_one_piece(length, count):
    """A raw key or an HMAC is 32 bytes. Leaving it out would leave it unchecked."""
    data = bytes(range(256)) * 5
    assert len(pieces(data[:length])) == count
    assert all(len(piece) == 32 for piece in pieces(data[:length]))


# ---- assert_not_on_disk: values that are stored in a changed form ----

ADDRESS = "Flat B2, Vaigai Enclave, No. 106/2, Punnagai Street, Melur, Madurai - 625106"


@pytest.mark.parametrize(
    "kind,value,stored",
    [
        ("ADDRESS", ADDRESS, b"Flat B2, Vaigai Enclave,\nNo. 106/2, Punnagai\nStreet, Melur"),
        ("ADDRESS", ADDRESS, b'{"building": "VAIGAI  ENCLAVE", "x": 1}'),
        ("ADDRESS", ADDRESS, "No. 106/2, Punnagai Street".encode("utf-16-le")),
        ("PERSON", "Murugan Selvaraj", b"owner=SELVARAJ;"),
        ("PERSON", "Murugan Selvaraj", b"Selvaraj,\n  Murugan"),
        ("PAN", "OSHDG8235O", b"OSHDG\n8235O"),
        ("AADHAAR", "3841 2753 5946", b"3841\n2753\n5946"),
    ],
)
def test_a_value_stored_in_a_changed_form_is_found_on_disk(tmp_path, kind, value, stored):
    (tmp_path / "other.bin").write_bytes(bytes(range(256)) * 20)
    (tmp_path / "one.txt").write_bytes(b"nothing here " + stored + b" or here")
    with pytest.raises(AssertionError):
        assert_not_on_disk(tmp_path, truth_with(kind, value))


def test_nothing_is_found_on_disk_in_a_folder_without_the_values(tmp_path):
    (tmp_path / "other.bin").write_bytes(bytes(range(256)) * 20)
    (tmp_path / "one.txt").write_bytes(b"Melur Taluk, Madurai District. Ref 1234. Mugan")
    for kind, value in [("ADDRESS", ADDRESS), ("PERSON", "Murugan Selvaraj")]:
        assert_not_on_disk(tmp_path, truth_with(kind, value))


# ---- storage_text: what a thief of the data folder could read ----

NOISE = random.Random(7).randbytes(20_000)  # the same bytes every run, like ciphertext


@pytest.mark.parametrize(
    "kind,value,stored",
    [
        ("PERSON", "Murugan Selvaraj", b"\x00name: Murugan Selvaraj\x00"),
        ("AADHAAR", "3841 2753 5946", b"\x01aadhaar 384127535946\x02"),
        ("PLOT_NO", "31-H", b"\x00plot_no=31-H\x00"),
        (
            "PERSON",
            "\u0bae\u0bc1\u0bb0\u0bc1\u0b95\u0ba9\u0bcd \u0b9a\u0bc6\u0bb2\u0bcd\u0bb5\u0bb0\u0bbe\u0b9c\u0bcd",
            None,
        ),
        (
            "PERSON",
            "\u0930\u093e\u091c\u0947\u0936 \u0915\u0941\u092e\u093e\u0930 \u0936\u0930\u094d\u092e\u093e",
            None,
        ),
    ],
)
def test_a_value_stored_as_text_is_caught_in_a_binary_blob(tmp_path, kind, value, stored):
    stored = stored or b"\x00" + value.encode() + b"\x00"  # Tamil and Devanagari, as UTF-8
    (tmp_path / "blob.db").write_bytes(NOISE[:9000] + stored + NOISE[9000:])
    with pytest.raises(AssertionError):
        assert_no_pii(storage_text(tmp_path), truth_with(kind, value))
        pytest.fail(f"missed {value!r} in a file", pytrace=False)


# Random bytes with "kaur" and "31hh" between bytes that do not print: the two chance matches
# of a real run (and a "31h" the check does count). Read as Latin-1 they match a name and a
# plot number; as text runs they do not.
CHANCE = b"\xf2\xa1\xae\xa3$v\xf2\xb0w\xaf\x00\x8fkaur\x033\x9c\xe0\x1b\x7f\xa9" + (
    b"\xe9\x136\xae\xe4\xb5\x01\xc1c@\xe69\x1c\xe6\x8731hh\xac\x00\xa9\xf2\x1b"
    b"\x9d31h\xac\xe2\x04"  # "31h" with no letter after it: the plot number as the check reads it
)


def test_random_bytes_that_spell_a_name_part_by_chance_are_not_a_leak(tmp_path):
    name = truth_with("PERSON", "Navpreet Kaur Khangura")
    plot = truth_with("PLOT_NO", "31-H")
    for truth in (name, plot):
        with pytest.raises(AssertionError):  # the check on the raw bytes is what was flaky
            assert_no_pii(CHANCE.decode("latin-1"), truth)
    (tmp_path / "sealed.bin").write_bytes(NOISE[:5000] + CHANCE + NOISE[5000:])
    for truth in (name, plot):
        assert_no_pii(storage_text(tmp_path), truth)


def test_readable_text_keeps_runs_of_six_printable_characters_only():
    assert readable_text(b"\x00abcdef\xff\xfeabcde\n123456 7\x00") == "abcdef\n123456 7"
    assert readable_text(b"") == ""
    assert readable_text(bytes(100)) == ""


# ---- cut_out: blinding a detector to one value and no more ----


@dataclass
class Found:
    start: int
    end: int


def test_a_finding_is_cut_around_the_value_not_dropped():
    text = "Pay Rajan Selvam of 12 Mill Road, 560066 today"
    value = "Mill Road, 560066"
    at = text.index(value)
    wide = Found(text.index("Rajan"), len(text))  # holds the value, with words either side
    inside, apart = Found(at, at + 4), Found(0, 3)
    cut = cut_out([wide, inside, apart], text, [value])
    assert [text[f.start : f.end] for f in cut] == ["Rajan Selvam of 12 ", " today", "Pay"]


def test_the_value_is_cut_out_however_it_is_written():
    text = "to MILL  road,\n560066 and"
    cut = cut_out([Found(0, len(text))], text, ["Mill Road, 560066"])
    assert [text[f.start : f.end] for f in cut] == ["to ", " and"]


def test_a_finding_away_from_the_value_is_left_as_it_is():
    text = "Rajan Selvam, 560066"
    assert cut_out([Found(0, 12)], text, ["999999"]) == [Found(0, 12)]


# ---- assert_error ----


@dataclass
class Reply:
    status_code: int
    text: str

    def json(self):
        return json.loads(self.text)


def test_an_error_reply_is_a_status_and_one_code():
    assert_error(Reply(404, '{"error": "not_found"}'), 404)
    assert_error(Reply(403, '{"error": "forbidden"}'), 401, 403)


@pytest.mark.parametrize(
    "status,text",
    [
        (200, '{"error": "not_found"}'),  # the wrong status
        (404, '{"error": "No such document: Murugan bill.pdf"}'),  # a sentence, not a code
        (404, '{"error": null}'),
        (404, '{"error": "not_found", "detail": "x"}'),  # another key
        (404, "{}"),
    ],
)
def test_an_error_reply_with_a_sentence_another_key_or_status_is_caught(status, text):
    with pytest.raises(AssertionError):
        assert_error(Reply(status, text), 404)


# ---- what the erasure check takes for a trace ----


@pytest.mark.parametrize(
    "text,secret",
    [
        (hashlib.sha256(b"a").hexdigest(), True),  # hex, as a fingerprint
        ("q83JHf0aP/+x9Zk2LmN7vB4cD5eR6tYu8wE1sA3dFg==", True),  # base64
        ('{"document_type": "EB_BILL", "extracted_fields": {}}', False),  # JSON
        ("The quick brown fox jumps over the lazy dog", False),
        ("a" * 40, False),  # one character repeated is not a key
        ("abc123", False),  # too short
    ],
)
def test_only_hex_or_base64_text_counts_as_a_trace(text, secret):
    assert looks_like_a_secret(text) is secret


class Rows:
    """The bit of the service that blobs_of and kept_values use."""

    def __init__(self, tmp_path):
        self.path = tmp_path / "x.db"

    def sql(self, query, *values):
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(query, values).fetchall()


DIGEST = hashlib.sha256(b"gone").hexdigest()


def result_json(owner: str) -> str:
    """Two results that share long stretches, as any two documents' results do."""
    fields = {
        f"field_{n}": {"value": f"v{n}", "confidence": 0.9, "source": "deterministic"}
        for n in range(60)
    }
    return json.dumps({"document_type": "EB_BILL", "owner": owner, **fields})


def test_a_result_stored_as_text_is_no_trace_and_does_not_fail_a_kept_document(tmp_path):
    service = Rows(tmp_path)
    service.sql("CREATE TABLE results (document_id TEXT, body TEXT)")
    service.sql("CREATE TABLE fingerprints (document_id TEXT, digest TEXT)")
    for who in ("gone", "kept"):
        service.sql("INSERT INTO results VALUES (?, ?)", who, result_json(who))
    service.sql("INSERT INTO fingerprints VALUES (?, ?)", "gone", DIGEST)
    service.sql(
        "INSERT INTO fingerprints VALUES (?, ?)", "kept", hashlib.sha256(b"kept").hexdigest()
    )

    assert blobs_of(service, "gone") == [(DIGEST).encode()]  # the digest, not the result
    # After erasing "gone", what is left is the kept document's rows. Slices of the result JSON
    # all appear there, so a service that stores result JSON passes. The digest does not.
    service.sql("DELETE FROM results WHERE document_id = 'gone'")
    kept = kept_values(service, "gone")
    assert pieces_only_in(result_json("gone").encode(), kept, every=1)  # slices that hold "gone"
    shared = result_json("gone").encode().replace(b"gone", b"kept")
    assert pieces_only_in(shared, kept, every=1) == []
    assert pieces_only_in((DIGEST).encode(), kept) != []


def test_the_documents_own_id_is_not_a_trace(tmp_path):
    service = Rows(tmp_path)
    service.sql("CREATE TABLE access_log (document_id TEXT, role TEXT)")
    identifier = "0123456789abcdef0123456789abcdef"
    service.sql("INSERT INTO access_log VALUES (?, ?)", identifier, "privileged")
    assert blobs_of(service, identifier) == []


# ---- assert_not_on_disk: numbers of ten or eleven digits ----


@pytest.mark.parametrize(
    "kind,value,stored",
    [
        ("PHONE", "98450 12345", b"98450-12345"),
        ("PHONE", "98450 12345", b"9845\n012345"),
        ("PHONE", "98450 12345", b'{"phone": ["98450", "12345"]}'),
        ("PHONE", "98450 12345", b"9 8 4 5 0 1 2 3 4 5"),
        ("CONSUMER_NO", "0000200432", b"0000 200432"),
        ("CONSUMER_NO", "0000200432", b"consumer 00002-00432."),
        ("CONSUMER_NO", "00-287-603-2709", b"0028 7603 2709"),
        ("CONSUMER_NO", "00-287-603-2709", b"002876032\n709"),
    ],
)
def test_a_number_stored_with_other_spacing_is_found_on_disk(tmp_path, kind, value, stored):
    (tmp_path / "other.bin").write_bytes(bytes(range(256)) * 20)
    (tmp_path / "one.txt").write_bytes(b"ref x " + stored + b" end")
    with pytest.raises(AssertionError):
        assert_not_on_disk(tmp_path, truth_with(kind, value))


@pytest.mark.parametrize(
    "stored",
    [
        # A timestamp's microseconds run on from its seconds: 09:00:00.000006 holds 9000000006.
        b'{"at": "2026-12-15T09:00:00.000006+00:00"}',
        b"2026-12-15 09:00:00.000006 and 1900000000.6",
    ],
)
def test_digits_that_only_run_together_by_chance_are_not_a_number(tmp_path, stored):
    (tmp_path / "one.txt").write_bytes(stored)
    assert_not_on_disk(tmp_path, truth_with("PHONE", "90000 00006"))


# ---- assert_processed ----


def _body(**more):
    field = {
        "value": "BESCOM",
        "confidence": 0.95,
        "source": "deterministic",
        "needs_review": False,
    }
    return {
        "status": "completed",
        "document_type": "EB_BILL",
        "extracted_fields": {"board_name": field},
        "warnings": [],
    } | more


def test_assert_processed_accepts_a_document_that_was_read():
    from tests.helpers import assert_processed

    truth = Truth("EB_BILL", {}, [], [])
    assert_processed(_body(), truth)
    assert_processed(
        _body(warnings=[{"code": "possible_injection", "fields": []}]),
        truth,
        warnings=["possible_injection"],
    )
    assert_processed(_body(extracted_fields={}), truth, has_fields=False)


@pytest.mark.parametrize(
    "body,kind",
    [
        (_body(status="failed", error="damaged_file"), "failed"),
        (_body(status="queued"), "not done"),
        (_body(document_type="UNKNOWN", extracted_fields={}), "unknown"),
        (_body(document_type="SALE_DEED"), "wrong type"),
        (_body(extracted_fields={}), "no fields"),
        (
            _body(
                extracted_fields={
                    "a": {
                        "value": None,
                        "confidence": 0,
                        "source": "deterministic",
                        "needs_review": False,
                    }
                }
            ),
            "only empty fields",
        ),
    ],
)
def test_assert_processed_refuses_a_document_that_was_not_really_read(body, kind):
    from tests.helpers import assert_processed

    with pytest.raises(AssertionError):
        assert_processed(body, Truth("EB_BILL", {}, [], []))


def test_assert_processed_wants_the_warnings_it_is_told_about():
    from tests.helpers import assert_processed

    with pytest.raises(AssertionError):
        assert_processed(_body(), Truth("EB_BILL", {}, [], []), warnings=["possible_injection"])


def test_needs_ocr_is_false_for_a_text_pdf_and_a_damaged_one_and_true_for_a_picture():
    """The OBS-2 test uploads a deliberately damaged PDF. Asking whether it needs OCR must give
    an answer, not crash on the file."""
    from tests.ocr_models import needs_ocr

    bill = make("bill_bescom", 1)
    assert needs_ocr(bill.data) is False
    assert needs_ocr(bill.data[: len(bill.data) // 2]) is False
    assert needs_ocr(as_image(bill).data) is True
