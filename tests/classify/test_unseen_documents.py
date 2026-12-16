"""Classification of 20 documents the classifier was never tuned on (samples/unseen/).

They were written on 16 Dec 2026 by an agent that saw only the brief, never the code or the
keyword lists: bills from six other boards, sale deeds in four state styles, a gift deed, a
rental agreement, an encumbrance certificate, three public documents, water and gas bills, an
email and a bank statement. The expected types below were written down before the documents
were run, from the documented behaviour (README "Assumptions").

Result: 17 of 20. The three misses are kept as strict xfails, not fixed: tuning the keywords on
this set would stop it being unseen. Each miss lands on a stricter level, never a looser one.
"""

import json
from pathlib import Path

import pytest

from padpp.classify.classifier import classify
from padpp.models import DocType, Page, RawDocument

FOLDER = Path(__file__).resolve().parents[2] / "samples" / "unseen"

EXPECTED = {
    "01_msedcl_bill.txt": DocType.EB_BILL,
    "02_tsspdcl_bill.txt": DocType.EB_BILL,
    "03_kseb_bill.txt": DocType.EB_BILL,
    "04_uppcl_bill.txt": DocType.EB_BILL,
    "05_wbsedcl_bill_ocr_noisy.txt": DocType.EB_BILL,
    "06_tatapower_ddl_ebill_sms.txt": DocType.EB_BILL,
    "07_sale_deed_karnataka.txt": DocType.SALE_DEED,
    "08_agreement_for_sale_maharashtra.txt": DocType.SALE_DEED,
    "09_sale_deed_delhi.txt": DocType.SALE_DEED,
    "10_sale_deed_two_sellers_two_buyers_long.txt": DocType.SALE_DEED,
    "11_gift_deed.txt": DocType.SALE_DEED,  # read as a sale deed (README)
    "12_leave_and_licence.txt": DocType.UNKNOWN,
    "13_encumbrance_certificate.txt": DocType.UNKNOWN,
    "14_state_govt_circular.txt": DocType.PUBLIC_NOTICE,
    "15_circle_rate_notification.txt": DocType.PUBLIC_NOTICE,
    "16_regulatory_commission_tariff_order.txt": DocType.PUBLIC_NOTICE,
    "17_municipal_water_bill.txt": DocType.UNKNOWN,
    "18_piped_gas_bill.txt": DocType.UNKNOWN,
    "19_business_email.txt": DocType.UNKNOWN,
    "20_bank_statement.txt": DocType.UNKNOWN,
}

# The misses, and why each is safe.
MISSES = {
    "05_wbsedcl_bill_ocr_noisy.txt": "heavy OCR noise ('ELECTR1CITY'): UNKNOWN, so RESTRICTED",
    "06_tatapower_ddl_ebill_sms.txt": "a 9-line SMS bill with few bill words: UNKNOWN",
    "16_regulatory_commission_tariff_order.txt": "tariff words win: EB_BILL, CONFIDENTIAL",
}


def _read(name: str) -> RawDocument:
    return RawDocument([Page(1, (FOLDER / name).read_text("utf-8"), [], False)])


def test_the_set_is_the_one_described():
    names = sorted(p.name for p in FOLDER.glob("*.txt"))
    assert names == sorted(EXPECTED)
    assert (
        sorted(entry["file"] for entry in json.loads((FOLDER / "truth.json").read_text())) == names
    )


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(name, marks=pytest.mark.xfail(strict=True, reason=MISSES[name]))
        if name in MISSES
        else name
        for name in EXPECTED
    ],
)
def test_an_unseen_document_gets_its_expected_type(name):
    assert classify(_read(name)).doc_type == EXPECTED[name]


@pytest.mark.parametrize("name", list(EXPECTED))
def test_no_private_document_is_ever_typed_public(name):
    """The one dangerous mistake: PUBLIC_NOTICE is the only type whose text may go out raw."""
    if EXPECTED[name] != DocType.PUBLIC_NOTICE:
        assert classify(_read(name)).doc_type != DocType.PUBLIC_NOTICE
