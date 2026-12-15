"""The rules for sale deeds: sections, people, money, property, boundaries and witnesses."""

from datetime import date
from decimal import Decimal

import pytest

from padpp.doctypes import HANDLERS, handlers_for
from padpp.doctypes.sale_deed.parties import parse_parties
from padpp.doctypes.sale_deed.sections import split_sections
from padpp.models import DocType, Field, Kind, Page, RawDocument, Sensitivity, Source
from synthetic.generate import make
from tests.doctypes.conftest import CONFIG, text_page
from tests.helpers import digital

DEED = HANDLERS[DocType.SALE_DEED]
SECTIONS = ("header", "parties", "recitals", "consideration", "schedule", "witnesses")


def values(fields):
    """What was found, without the fields that are empty."""
    return {name: field.value for name, field in fields.items() if field.value is not None}


def as_read(truth_fields):
    """The truth as the rules write a value: the price in words is an amount, like the price."""
    return {
        name: Decimal(value) if name == "consideration_in_words" else value
        for name, value in truth_fields.items()
    }


def codes(issues):
    return [issue.code for issue in issues]


def count(fields, group):
    return len(
        {n.split(".")[1] for n, f in fields.items() if n.startswith(f"{group}.") and f.value}
    )


def accuracy(fields, truth):
    """The share of the truth's fields that were read exactly."""
    got, want = values(fields), as_read(truth)
    return sum(got.get(name) == value for name, value in want.items()) / len(want)


def fields_with(**given):
    out = {spec.name: Field(None, 0.0, Source.deterministic) for spec in DEED.fields}
    for name, value in given.items():
        out[name] = Field(value, 0.95, Source.deterministic)
    return out


# ---- Reading a whole deed ----


@pytest.mark.parametrize("seed", range(1, 6))
def test_digital_deed_reads_every_field(seed, read):
    sample = make("deed_simple", seed)
    assert values(DEED.extract(read(sample))) == as_read(sample.truth.fields)


@pytest.mark.parametrize("seed", range(1, 4))
def test_five_page_deed_with_five_people_reads_every_field(seed, read):
    sample = digital("deed_multi_scan", seed)
    assert values(DEED.extract(read(sample))) == as_read(sample.truth.fields)


def test_the_deed_with_hidden_instructions_is_still_read(read):
    sample = make("deed_injection", 1)
    assert values(DEED.extract(read(sample))) == as_read(sample.truth.fields)


def test_scanned_deed_gets_all_the_people(read):
    sample = make("deed_multi_scan", 1)
    found = DEED.extract(read(sample))
    assert count(found, "sellers") == 2 and count(found, "buyers") == 3
    assert accuracy(found, sample.truth.fields) >= 0.9


def test_a_scan_is_trusted_less_than_a_text_layer(read):
    scan = DEED.extract(read(make("deed_multi_scan", 1)))
    text = DEED.extract(read(digital("deed_multi_scan", 1)))
    assert {f.source for f in text.values() if f.value is not None} == {Source.deterministic}
    assert {f.source for f in scan.values() if f.value is not None} == {Source.ocr_rule}
    assert scan["document_number"].confidence < text["document_number"].confidence


# ---- Sections ----


def test_sections_cover_the_parts_of_a_deed(read):
    doc = read(make("deed_simple", 1))
    found = split_sections(doc)
    assert list(found) == list(SECTIONS)
    part = {name: doc.text[a:b] for name, (a, b) in found.items()}
    assert "Document No. 99570/2026" in part["header"] and "SALE DEED" not in part["header"]
    assert "Mohammed Irfan Shaikh" in part["parties"] and "WHEREAS" not in part["parties"]
    assert part["recitals"].lstrip().startswith("WHEREAS")
    assert "23,02,000" in part["consideration"] and "Plot No." not in part["consideration"]
    assert "Survey No. 9780/14C" in part["schedule"] and "WITNESSES" not in part["schedule"]
    assert part["witnesses"].lstrip().startswith("WITNESSES")
    assert "Murugan Selvaraj" in part["witnesses"]


def test_a_part_that_is_not_there_is_empty(read_pages):
    found = split_sections(read_pages("Nothing here, only a letter."))
    assert list(found) == list(SECTIONS)
    # With no title the opening is taken to be the people. Nothing else is found.
    assert all(a == b for name, (a, b) in found.items() if name != "parties")


def test_sections_for_missing_fields_are_only_their_own_parts(read):
    doc = read(make("deed_simple", 1))
    found = split_sections(doc)
    assert DEED.sections(doc, ["witnesses.0"]) == [found["witnesses"]]
    assert DEED.sections(doc, ["sale_consideration", "consideration_in_words"]) == [
        found["consideration"]
    ]
    assert DEED.sections(doc, ["boundaries.north", "property.village"]) == [found["schedule"]]
    two = DEED.sections(doc, ["sellers.0.age", "stamp_duty"])
    assert two == sorted([found["header"], found["parties"]])


def test_sections_fall_back_to_the_whole_text_when_a_part_is_not_found(read_pages):
    doc = read_pages("Nothing here, only a letter.")
    assert DEED.sections(doc, ["witnesses.0"]) == [(0, len(doc.text))]
    assert DEED.sections(doc, []) == []


# ---- People ----


def test_party_split_across_pages(read_pages):
    doc = read_pages("Thiru. Murugan", "Selvaraj, S/o. Chinnasamy, aged about 58 years")
    sellers, _ = parse_parties(doc.text)
    assert (sellers[0].name, sellers[0].relation, sellers[0].age) == ("Murugan Selvaraj", "S/o", 58)
    assert sellers[0].relative_name == "Chinnasamy"


def test_a_page_footer_inside_a_party_is_not_part_of_the_name(read_pages):
    footer = "Sheet {}\nSub Registrar Office Salem"
    first = "SALE DEED\nBY\nThiru. Murugan\n" + footer.format(1)
    second = "Selvaraj, S/o. Chinnasamy, aged about 58 years, residing at No. 4, Gandhi Road,\n"
    doc = read_pages(first, second + footer.format(2), "x\n" + footer.format(3))
    found = DEED.extract(doc)
    assert found["sellers.0.name"].value == "Murugan Selvaraj"
    assert found["sellers.0.age"].value == 58


def test_buyers_follow_the_divider_and_wording_may_differ(read_pages):
    text = (
        "Mr. Ravi Kumar, S/o. Mohan Kumar, aged 45 years, residing at 4, Mill Road, Pune - 411001\n"
        "and Mrs. Latha Ravi, W/o. Ravi Kumar, aged 41 years, residing at 4, Mill Road, Pune - "
        "411001, hereinafter called the Seller.\n"
        "In favour of\n"
        "Ms. Anita Rao, D/o. Venkat Rao, aged 30 years, residing at 7, Park Lane, Pune - 411002, "
        "hereinafter called the Buyer."
    )
    sellers, buyers = parse_parties(text)
    assert [(p.name, p.relation, p.relative_name, p.age) for p in sellers] == [
        ("Ravi Kumar", "S/o", "Mohan Kumar", 45),
        ("Latha Ravi", "W/o", "Ravi Kumar", 41),
    ]
    assert [(p.name, p.relation, p.address) for p in buyers] == [
        ("Anita Rao", "D/o", "7, Park Lane, Pune - 411002")
    ]


def test_ids_belong_to_the_person_who_prints_them(read_pages):
    text = (
        "Sri. A One, S/o. B One, aged 40 years, residing at 1, X Road, Pune - 411001, "
        "holding PAN ABCPA1234A and Aadhaar No. 2345 6789 0123, hereinafter called the Vendor.\n"
        "TO AND IN FAVOUR OF\n"
        "Sri. C Two, S/o. D Two, aged 50 years, residing at 2, Y Road, Pune - 411002, "
        "Aadhaar No. 3456 7890 1234, hereinafter called the Purchaser."
    )
    [seller], [buyer] = parse_parties(text)
    assert (seller.pan, seller.aadhaar) == ("ABCPA1234A", "2345 6789 0123")
    assert (buyer.pan, buyer.aadhaar) == (None, "3456 7890 1234")


def test_what_a_scan_changes_is_put_right_where_it_is_safe_to(read_pages):
    # A dropped space after the title, an Aadhaar with no spaces, a dash with none beside it.
    text = (
        "Sri.Ningegowda, S/o. Basavaiah, aged 47 years, residing at 4, Mill Road, Pune- 411001, "
        "Aadhaar No. 387684204951, PAN ABCPA1234A."
    )
    [seller], _ = parse_parties(text)
    assert seller.name == "Ningegowda"
    assert seller.aadhaar == "3876 8420 4951"
    assert seller.address == "4, Mill Road, Pune - 411001"


def test_a_party_with_no_address_or_ids_has_those_empty(read_pages):
    [seller], _ = parse_parties("Sri. Ravi Kumar, S/o. Mohan Kumar, aged 45 years")
    assert (seller.address, seller.aadhaar, seller.pan) == (None, None, None)


def test_no_parties_in_a_text_with_none(read_pages):
    assert parse_parties("This is a letter about nothing.") == ([], [])


# ---- Money ----


def deed_text(
    price="Rs. 12,34,567.00 (Rupees Twelve Lakh Thirty-Four Thousand Five Hundred Sixty Seven Only)",
):
    return (
        "SALE DEED\n"
        "Sri. Ravi Kumar, S/o. Mohan Kumar, aged 45 years, hereinafter called the Seller.\n"
        "TO AND IN FAVOUR OF\n"
        "Smt. Anita Rao, D/o. Venkat Rao, aged 30 years, hereinafter called the Buyer.\n"
        f"WHEREAS the Buyer agreed to buy it for a sale consideration of {price}, and so on.\n"
    )


def test_indian_figures_and_words_give_the_same_amount(read_pages):
    found = DEED.extract(read_pages(deed_text()))
    assert found["sale_consideration"].value == Decimal("1234567.00")
    assert found["consideration_in_words"].value == Decimal(1234567)
    assert DEED.check(found) == []


def test_words_and_figures_must_agree():
    issues = DEED.check(
        fields_with(sale_consideration=Decimal(4575000), consideration_in_words=Decimal(4557000))
    )
    assert codes(issues) == ["consideration_mismatch"]
    assert issues[0].fields == ("sale_consideration", "consideration_in_words")


def test_agreeing_words_and_figures_raise_nothing():
    same = fields_with(
        sale_consideration=Decimal("4575000.00"), consideration_in_words=Decimal(4575000)
    )
    assert DEED.check(same) == []
    assert DEED.check(fields_with(sale_consideration=Decimal(4575000))) == []


def test_words_that_are_not_legible_are_left_empty_without_a_warning(read_pages):
    found = DEED.extract(
        read_pages(deed_text("Rs. 12,34,567/- (Rupees Twelve Lakh Thirty-Fxxr Thousand Only)"))
    )
    assert found["sale_consideration"].value == Decimal(1234567)
    assert found["consideration_in_words"].value is None
    assert DEED.check(found) == []


def test_figures_with_no_words_are_fine(read_pages):
    found = DEED.extract(read_pages(deed_text("Rs. 5,00,000/-")))
    assert found["sale_consideration"].value == Decimal(500000)
    assert found["consideration_in_words"].value is None


def test_a_missing_price_is_a_gap(read_pages):
    from padpp.confidence import gaps

    found = DEED.extract(read_pages("SALE DEED\nSomething else\n"))
    assert "sale_consideration" in gaps(found, DEED)


# ---- Property and boundaries ----


def schedule(boundaries):
    return (
        "SALE DEED\nWHEREAS x\nSCHEDULE OF PROPERTY\n"
        "All that vacant site bearing Plot No. 12-A, comprised in Survey No. 45/2B, situated at "
        "Kamalapuram Village, Omalur Taluk, Salem District, measuring 1,200 Sq. Ft.\n"
        f"{boundaries}\nIN WITNESS WHEREOF the parties signed.\nWITNESSES:\n"
        "1. Murugan Selvaraj, S/o. Chinnasamy\n2. Smt. Kala Devi\n3. Sri. Mani\n"
    )


def test_property_parts_are_read_one_by_one(read_pages):
    found = DEED.extract(read_pages(schedule("NORTH BY - A road")))
    got = values(found)
    assert {k: v for k, v in got.items() if k.startswith("property.")} == {
        "property.survey_number": "45/2B",
        "property.plot_number": "12-A",
        "property.area": "1,200",
        "property.area_unit": "Sq. Ft.",
        "property.village": "Kamalapuram",
        "property.taluk": "Omalur",
        "property.district": "Salem",
    }


def test_the_last_extent_is_the_one_sold(read_pages):
    text = (
        "SALE DEED\nSCHEDULE A\nLand in Survey No. 1, Kuppam Village, Hosur Taluk, Salem District, "
        "measuring in all 6 Acres 3 Guntas.\nSCHEDULE B\nSite Plot No. 9, measuring 2,400 Sq. Ft. "
        "and bounded on the:\nEast by : A road\n"
    )
    found = DEED.extract(read_pages(text))
    assert (found["property.area"].value, found["property.area_unit"].value) == ("2,400", "Sq. Ft.")


def test_boundaries_in_any_order_with_wrapped_names(read_pages):
    text = schedule(
        "BOUNDED ON THE\n"
        "West by :         Plot No. 3 belonging to Smt. Kayalvizhi\n"
        "                  Ezhilarasan\n"
        "East by :         20 feet wide road\n"
        "North by :        Vacant land\n"
        "South by :        Land in Survey No. 7 belonging to Sri. Mani\n"
    )
    found = DEED.extract(read_pages(text))
    assert found["boundaries.west"].value == "Plot No. 3 belonging to Smt. Kayalvizhi Ezhilarasan"
    assert found["boundaries.east"].value == "20 feet wide road"
    assert found["boundaries.north"].value == "Vacant land"
    assert found["boundaries.south"].value == "Land in Survey No. 7 belonging to Sri. Mani"


def test_boundaries_are_cleaned_inside_so_they_are_free_text_with_no_kind(read_pages):
    found = DEED.extract(read_pages(schedule("North by : Plot 4 belonging to Sri. Mani")))
    side = found["boundaries.north"]
    assert side.free_text and side.kind is None


def test_a_missing_side_is_empty_not_invented(read_pages):
    found = DEED.extract(read_pages(schedule("North by : A road")))
    assert found["boundaries.north"].value == "A road"
    assert [found[f"boundaries.{s}"].value for s in ("south", "east", "west")] == [None] * 3


# ---- Witnesses ----


def test_witnesses_are_names_only(read_pages):
    found = DEED.extract(read_pages(schedule("North by : A road")))
    assert [found[f"witnesses.{n}"].value for n in range(3)] == [
        "Murugan Selvaraj",
        "Kala Devi",
        "Mani",
    ]


# ---- Registration details ----


def test_registration_details_come_from_the_top_of_the_deed(read_pages):
    text = (
        "REGISTRATION DEPARTMENT\n"
        "Document No. 1234/2026       Book 1\n"
        "Date of Registration 02-03-2026       Sub-Registrar Office Hosur\n"
        "Stamp Duty Rs. 70,000/-       Registration Fee Rs. 20,000/-\n"
        "SALE DEED\nexecuted on 1st day of March 2026\nregistered as Document No. 99/2019 earlier\n"
    )
    found = DEED.extract(read_pages(text))
    assert values(found) == {
        "document_number": "1234/2026",
        "registration_date": date(2026, 3, 2),
        "sub_registrar_office": "Hosur",
        "stamp_duty": Decimal(70000),
        "registration_fee": Decimal(20000),
    }


def test_a_registration_date_that_is_not_one_is_not_read(read_pages):
    found = DEED.extract(read_pages("Date of Registration 45-13-2026\nSALE DEED\n"))
    assert found["registration_date"].value is None


# ---- What each field is for ----


def test_every_sensitive_deed_field_has_a_kind():
    locked = (
        "sellers",
        "buyers",
        "property",
        "witnesses",
        "sale_consideration",
        "consideration_in_words",
        "stamp_duty",  # duty is a share of the price, so it gives the price away
        "registration_fee",
    )
    assert all(
        f.kind
        for f in DEED.fields
        if f.name.startswith(locked) and not f.name.endswith((".age", ".relation"))
    )
    assert not any(f.kind for f in DEED.fields if f.name.endswith((".age", ".relation")))


def test_every_person_found_gets_the_kinds_of_the_first(read):
    found = DEED.extract(read(digital("deed_multi_scan", 1)))
    kinds = {
        name.split(".", 2)[2]: f.kind for name, f in found.items() if name.startswith("buyers.2.")
    }
    assert kinds == {
        "name": Kind.PERSON,
        "relation": None,
        "relative_name": Kind.PERSON,
        "age": None,
        "address": Kind.ADDRESS,
        "aadhaar": Kind.AADHAAR,
        "pan": Kind.PAN,
    }


def test_the_free_text_boundaries_are_the_only_unkinded_text_with_a_person_inside(read):
    found = DEED.extract(read(digital("deed_multi_scan", 1)))
    unkinded = {n for n, f in found.items() if f.value is not None and f.kind is None}
    assert {n for n in unkinded if found[n].free_text} == {
        f"boundaries.{s}" for s in ("north", "south", "east", "west")
    }


# ---- The type itself ----


def test_a_deed_is_restricted_and_found_by_its_words(read):
    assert DEED.doc_type == DocType.SALE_DEED
    assert DEED.base_sensitivity == Sensitivity.RESTRICTED
    assert DEED.keywords["sale deed"] > 0


def test_the_deed_type_is_made_from_a_config_folder(tmp_path):
    import shutil

    config = tmp_path / "config"
    shutil.copytree(CONFIG, config)
    handler = handlers_for(config)[DocType.SALE_DEED]
    assert handler is not DEED and handler.keywords == DEED.keywords


def test_another_wording_needs_only_a_word_in_the_language_file(tmp_path, read_pages):
    import shutil

    text = deed_text().replace("SALE DEED", "CONVEYANCE DEED")
    assert DEED.extract(read_pages(text))["sellers.0.name"].value == "Ravi Kumar"

    config = tmp_path / "config"
    shutil.copytree(CONFIG, config)
    english = config / "languages" / "en.yaml"
    english.write_text(
        english.read_text().replace("title: [Sale Deed,", "title: [Conveyance Deed, Sale Deed,")
    )
    assert "Conveyance Deed" in english.read_text()
    changed = handlers_for(config)[DocType.SALE_DEED]
    assert changed.extract(read_pages(text))["sellers.0.name"].value == "Ravi Kumar"


def test_page_text_without_words_boxes_is_read_too(read_pages):
    # OCR gives boxes, a Word file gives none: either way the page's text is all that is used.
    page = text_page(deed_text())
    assert DEED.extract(RawDocument([page]))["sale_consideration"].value == Decimal("1234567.00")


def test_an_empty_document_is_all_gaps(read_pages):
    found = DEED.extract(RawDocument([Page(1, "", [], False)]))
    assert values(found) == {}
    assert DEED.check(found) == []
