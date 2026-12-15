"""How sensitive a document is: its type sets a floor, and what was found can only raise it."""

import pytest

from padpp.models import DocType, Kind, Sensitivity
from padpp.privacy.sensitivity import decide_sensitivity


@pytest.mark.parametrize(
    "doc_type,kinds,want",
    [
        (DocType.PUBLIC_NOTICE, set(), "PUBLIC"),
        (DocType.PUBLIC_NOTICE, {Kind.PERSON}, "INTERNAL"),
        (DocType.PUBLIC_NOTICE, {Kind.AADHAAR}, "RESTRICTED"),
        (DocType.EB_BILL, {Kind.PERSON}, "CONFIDENTIAL"),
        (DocType.EB_BILL, {Kind.PAN}, "RESTRICTED"),
        (DocType.SALE_DEED, set(), "RESTRICTED"),
        (DocType.UNKNOWN, set(), "RESTRICTED"),
        (DocType.STRUCTURED_DATA, set(), "INTERNAL"),
        (DocType.STRUCTURED_DATA, {Kind.PHONE}, "CONFIDENTIAL"),
    ],
)
def test_sensitivity(doc_type, kinds, want):
    assert decide_sensitivity(doc_type, kinds).name == want


@pytest.mark.parametrize("kind", [Kind.AADHAAR, Kind.PAN])
@pytest.mark.parametrize("doc_type", list(DocType))
def test_an_aadhaar_or_pan_makes_any_document_restricted(doc_type, kind):
    assert decide_sensitivity(doc_type, {kind}).name == "RESTRICTED"


@pytest.mark.parametrize("kind", [Kind.AMOUNT, Kind.EXTENT, Kind.NUMBER, Kind.CODE, Kind.PINCODE])
def test_a_notice_does_not_rise_for_things_that_name_nobody(kind):
    # A fee, a tender number or a PIN code in a notice says nothing about a person.
    assert decide_sensitivity(DocType.PUBLIC_NOTICE, {kind}).name == "PUBLIC"


@pytest.mark.parametrize(
    "kind",
    [k for k in Kind if k not in (Kind.AMOUNT, Kind.EXTENT, Kind.NUMBER, Kind.CODE, Kind.PINCODE)],
)
def test_every_other_kind_lifts_a_notice(kind):
    # When unsure, block: a kind that is new counts as personal until it is named here.
    assert decide_sensitivity(DocType.PUBLIC_NOTICE, {kind}).name != "PUBLIC"


def test_a_type_added_later_starts_where_it_says_and_rises_when_it_holds_personal_data():
    # Adding a document type is one folder and two lines: nothing here changes (EXT-1).
    assert decide_sensitivity("RECEIPT", set(), Sensitivity.INTERNAL) == Sensitivity.INTERNAL
    assert decide_sensitivity("RECEIPT", {Kind.PERSON}, Sensitivity.INTERNAL) == (
        Sensitivity.CONFIDENTIAL
    )
    assert decide_sensitivity("RECEIPT", {Kind.PAN}, Sensitivity.INTERNAL) == Sensitivity.RESTRICTED


def test_a_type_that_says_nothing_is_restricted():
    assert decide_sensitivity("RECEIPT", set()) == Sensitivity.RESTRICTED
