import pytest

from padpp.classify.classifier import MIN_SCORE, Classification, classify
from padpp.models import DocType, Page, RawDocument
from synthetic.generate import make


@pytest.mark.parametrize(
    "template", ["bill_bescom", "bill_tangedco"]
)  # each later type adds its own
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_classifies_samples(template, seed, read):
    sample = make(template, seed)
    assert classify(read(sample)).doc_type == sample.truth.doc_type


def test_unclear_text_is_unknown(read_text):
    assert classify(read_text("Minutes of the annual sports day")).doc_type == DocType.UNKNOWN


def test_a_text_that_only_mentions_a_bill_is_unknown(read_text):
    text = (
        "Members who want a parking pass should bring their latest electricity bill "
        "or a copy of their sale deed to the meeting on Sunday."
    )
    assert classify(read_text(text)).doc_type == DocType.UNKNOWN


def test_a_page_with_no_text_is_unknown():
    scan = RawDocument([Page(1, "", [], True)])
    assert classify(scan).doc_type == DocType.UNKNOWN


def test_the_result_says_how_sure_it_is(read):
    found = classify(read(make("bill_bescom", 1)))
    assert isinstance(found, Classification) and 0.5 < found.confidence <= 1.0
    assert classify(RawDocument([])).confidence == 0.0


class Handler:
    def __init__(self, doc_type, keywords):
        self.doc_type, self.keywords = doc_type, keywords


def test_a_near_tie_is_unknown(read_text):
    handlers = {
        DocType.EB_BILL: Handler(DocType.EB_BILL, {"alpha": MIN_SCORE}),
        DocType.SALE_DEED: Handler(DocType.SALE_DEED, {"beta": MIN_SCORE}),
    }
    assert classify(read_text("alpha beta"), handlers).doc_type == DocType.UNKNOWN
    assert classify(read_text("alpha"), handlers).doc_type == DocType.EB_BILL


def test_a_clear_winner_beats_a_weaker_rival(read_text):
    handlers = {
        DocType.EB_BILL: Handler(DocType.EB_BILL, {"alpha": 4 * MIN_SCORE}),
        DocType.SALE_DEED: Handler(DocType.SALE_DEED, {"beta": MIN_SCORE}),
    }
    assert classify(read_text("alpha beta"), handlers).doc_type == DocType.EB_BILL


def test_a_score_below_the_minimum_is_unknown(read_text):
    handlers = {DocType.EB_BILL: Handler(DocType.EB_BILL, {"alpha": MIN_SCORE - 1})}
    assert classify(read_text("alpha"), handlers).doc_type == DocType.UNKNOWN


def test_a_phrase_counts_as_a_whole_word_in_any_case(read_text):
    handlers = {DocType.EB_BILL: Handler(DocType.EB_BILL, {"units consumed": MIN_SCORE})}
    assert classify(read_text("UNITS   Consumed"), handlers).doc_type == DocType.EB_BILL
    assert classify(read_text("subunits consumedx"), handlers).doc_type == DocType.UNKNOWN


def test_a_type_added_to_the_list_is_found(read_text):
    handlers = {DocType.PUBLIC_NOTICE: Handler(DocType.PUBLIC_NOTICE, {"circular": MIN_SCORE})}
    assert classify(read_text("A circular"), handlers).doc_type == DocType.PUBLIC_NOTICE


EC_TEXT = """GOVERNMENT OF TAMIL NADU - REGISTRATION DEPARTMENT
ENCUMBRANCE CERTIFICATE (Form 15)
Sub Registrar Office: Annur        EC No. EC/90311/2026
Period searched: 01-01-2010 to 31-10-2026
Property: Survey No. 9412/3, Kanuvai Village, Coimbatore North Taluk
Sl  Date        Nature          Executant              Claimant                Doc No.
1   12-05-2014  Sale Deed       Muthusamy Kandasamy     Ramasamy Gounder        90120/2014
Consideration: Rs. 6,50,000/- (2014)
"""


def test_an_encumbrance_certificate_is_not_a_sale_deed(read_text):
    """It lists sale deeds, so the words of a deed are in it, but it is not one: a deed's reader
    would give it confident, wrong header values. Unknown is the safe answer (RESTRICTED)."""
    assert classify(read_text(EC_TEXT)).doc_type == DocType.UNKNOWN
    statement = EC_TEXT.replace("ENCUMBRANCE CERTIFICATE (Form 15)", "STATEMENT OF ENCUMBRANCES")
    assert classify(read_text(statement)).doc_type == DocType.UNKNOWN


def test_a_sale_deed_that_mentions_an_encumbrance_certificate_is_still_a_sale_deed(read, read_text):
    deed = read(make("deed_simple", 1)).text
    text = deed + "\nThe Encumbrance Certificate for the property is attached."
    assert classify(read_text(text)).doc_type == DocType.SALE_DEED
