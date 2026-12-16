"""The unseen documents in the evaluation: each truth finds its document, and the report says
when a document got a level lower than it should."""

from evaluation.run import UNSEEN, Row, _unseen, _unseen_section


def test_every_unseen_truth_has_exactly_one_document():
    truths = sorted(UNSEEN.glob("*.truth.json"))
    found = _unseen()
    assert len(found) == len(truths) == 15
    assert len({path for path, *_ in found}) == 15


def test_a_document_without_fields_to_score_says_so():
    scored = {path.name: scored for path, _truth, _least, scored in _unseen()}
    assert scored["transactions.json"] is False and scored["bill_tsspdcl.pdf"] is True


def test_a_level_lower_than_expected_is_marked_too_low():
    rows = [
        Row("unseen/a", None, "completed", "UNKNOWN", "UNKNOWN", "PUBLIC", "CONFIDENTIAL"),
        Row("unseen/b", None, "completed", "EB_BILL", "EB_BILL", "RESTRICTED", "CONFIDENTIAL"),
    ]
    text = "\n".join(_unseen_section(rows))
    assert "PUBLIC (too low)" in text and "RESTRICTED (safe)" in text
    assert "Level safe for 1 of 2." in text
