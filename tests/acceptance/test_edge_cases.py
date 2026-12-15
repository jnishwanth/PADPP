"""Tricky documents: brief section 8."""

import io
from dataclasses import replace
from decimal import Decimal

import pypdfium2
import pytest
from PIL import ImageDraw, ImageFilter

from synthetic.common import in_words, rupees
from synthetic.generate import Sample, make
from tests.helpers import as_image, digital, flat_fields, redraw, share_right, wrong_fields
from tests.plugin import pending, req

# ---- EDGE-1: turned and tilted scans ----


@req("EDGE-1")
@pending("Task 15")
@pytest.mark.parametrize("turn,tilt", [(90, 0), (180, 0), (270, 0), (0, 4), (0, -4)])
def test_a_turned_or_tilted_scan_is_still_read(read_once, turn, tilt):
    """On top of the 1.2 degrees the scan is already tilted by."""
    scan = make("bill_tangedco_scan", 1)
    reading = read_once(as_image(scan, turn=turn, tilt=tilt))
    assert share_right(reading.restored, scan.truth) >= 0.9, wrong_fields(
        reading.restored, scan.truth
    )


# ---- EDGE-2: text that can't be read ----


def smudged(template: str, seed: int, words: str) -> Sample:
    """A picture of the page with these words smeared until nobody could read them."""
    sample = digital(template, seed)
    page = pypdfium2.PdfDocument(sample.data)[0]
    scale = 200 / 72
    picture = page.render(scale=scale, grayscale=True).to_pil()
    found, search = [], page.get_textpage().search(words)
    while hit := search.get_next():
        found.append(hit)
    assert found, f"{words!r} is not printed"
    text, height = page.get_textpage(), page.get_height()
    for start, count in found:
        boxes = [text.get_charbox(i) for i in range(start, start + count)]
        left, bottom = min(b[0] for b in boxes), min(b[1] for b in boxes)
        right, top = max(b[2] for b in boxes), max(b[3] for b in boxes)
        area = tuple(
            round(n)
            for n in (
                left * scale - 4,
                (height - top) * scale - 4,
                right * scale + 4,
                (height - bottom) * scale + 4,
            )
        )
        smear = picture.crop(area).filter(ImageFilter.GaussianBlur(7))
        picture.paste(smear, area[:2])
        ImageDraw.Draw(picture).ellipse(area, fill=110)
    file = io.BytesIO()
    picture.save(file, "PNG")
    return replace(sample, name="smudged.png", data=file.getvalue())


@req("EDGE-2")
@pending("Task 15")
@pytest.mark.parametrize("field", ["consumer_number", "consumer_name", "due_date"])
def test_a_smudged_field_comes_back_empty_or_flagged_never_confidently_wrong(service, field):
    bill = digital("bill_tangedco", 1)
    value = bill.truth.fields[field]
    printed = value.strftime("%d-%m-%Y") if field == "due_date" else value
    body = service.upload(smudged("bill_tangedco", 1, printed))
    restored = service.restore(body["document_id"])
    got = flat_fields(restored)[field]
    assert got["value"] is None or got["needs_review"], got

    # The rest of the bill is still read.
    others = [name for name in bill.truth.fields if name != field]
    assert share_right(restored, bill.truth, *others) >= 0.9


# ---- EDGE-3: several sellers and buyers ----


@req("EDGE-3")
@pending("Task 16")
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_two_sellers_and_three_buyers_stay_apart_with_their_own_details(read_once, seed):
    deed = read_once(digital("deed_multi_scan", seed))
    fields = deed.restored["extracted_fields"]
    assert (len(fields["sellers"]), len(fields["buyers"])) == (2, 3)
    assert wrong_fields(deed.restored, deed.truth, "sellers", "buyers") == {}


@req("EDGE-3")
@pending("Task 16")
def test_on_the_scan_nobody_gets_someone_elses_details(read_once):
    """OCR may misread a letter, but a value must never move to another person."""
    deed = read_once(make("deed_multi_scan", 1))
    fields = deed.restored["extracted_fields"]
    assert (len(fields["sellers"]), len(fields["buyers"])) == (2, 3)
    assert share_right(deed.restored, deed.truth, "sellers", "buyers") >= 0.9

    got, truth = flat_fields(deed.restored), deed.truth.fields
    people = [f"sellers.{n}" for n in range(2)] + [f"buyers.{n}" for n in range(3)]
    for person in people:
        for detail in ("name", "relative_name", "age", "address", "pan"):
            mine = got[f"{person}.{detail}"]["value"]
            for other in people:
                theirs = truth[f"{other}.{detail}"]
                if other != person and theirs != truth[f"{person}.{detail}"]:
                    assert mine != theirs, f"{person} has {other}'s {detail}"


# ---- EDGE-4: Indian figures and amounts in words ----


@req("EDGE-4")
@pending("Task 16")
def test_indian_figures_and_words_give_the_same_amount(service):
    deed = digital("deed_simple", 1)
    price = deed.truth.fields["sale_consideration"]
    printed = f"Rs. {rupees(price, paise=False)}/- (Rupees {in_words(int(price))} Only)"
    new = "₹12,34,567.00 (Rupees Twelve Lakh Thirty-Four Thousand Five Hundred Sixty Seven Only)"
    deed = redraw("deed_simple", 1, {printed: new})
    deed.truth.fields |= {
        "sale_consideration": Decimal(1234567),
        "consideration_in_words": 1234567,
    }
    body = service.upload(deed)

    fields = service.restore(body["document_id"])["extracted_fields"]
    amounts = [fields[name]["value"] for name in ("sale_consideration", "consideration_in_words")]
    assert amounts == ["1234567.00", "1234567.00"]
    assert "consideration_mismatch" not in [w["code"] for w in body["warnings"]]
