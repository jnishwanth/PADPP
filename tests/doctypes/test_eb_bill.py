import re
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from padpp.confidence import ASK_LLM, after_checks, gaps
from padpp.doctypes import HANDLERS
from padpp.doctypes.eb_bill import EbBill
from padpp.doctypes.labels import find_labelled
from padpp.models import DocType, Field, Issue, Kind, Page, RawDocument, Sensitivity, Source
from synthetic.generate import make
from tests.doctypes.conftest import CONFIG, text_page

EB = HANDLERS[DocType.EB_BILL]
TEMPLATES = ["bill_bescom", "bill_tangedco"]
SEEDS = range(1, 11)


def page(text):
    return text_page(text)


def fields(**values):
    """Fields as extract() makes them, with only these set. Numbers with a point are amounts."""
    out = {spec.name: Field(None, 0.0, Source.deterministic) for spec in EB.fields}
    for name, value in values.items():
        if isinstance(value, float):
            value = Decimal(str(value))
        out[name] = Field(value, 0.95, Source.deterministic)
    return out


def codes(issues):
    return [issue.code for issue in issues]


# ---- Reading the two boards ----


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("seed", SEEDS)
def test_reads_every_field(template, seed, read):
    s = make(template, seed)
    got = {k: f.value for k, f in EB.extract(read(s)).items()}
    assert got == s.truth.fields


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("seed", SEEDS)
def test_a_wrapped_address_comes_out_as_one_value_with_single_spaces(template, seed, read):
    s = make(template, seed)
    got = EB.extract(read(s))
    for kind, value in s.truth.pii:
        if kind == "ADDRESS":
            assert got["service_address"].value == value
            assert "  " not in got["service_address"].value
            assert "\n" not in got["service_address"].value


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_field_the_bill_has_is_listed_and_nothing_else(template, read):
    s = make(template, 1)
    assert list(EB.extract(read(s))) == [spec.name for spec in EB.fields]
    assert set(s.truth.fields) == {spec.name for spec in EB.fields}


@pytest.mark.parametrize("template", TEMPLATES)
@pytest.mark.parametrize("seed", range(1, 4))
def test_a_bill_the_rules_read_fully_passes_its_own_checks(template, seed, read):
    got = EB.extract(read(make(template, seed)))
    assert EB.check(got) == []
    assert gaps(got, EB) == []
    assert not any(f.needs_review for f in after_checks(got, []).values())


def test_the_personal_fields_carry_their_kind_and_no_other_does(read):
    got = EB.extract(read(make("bill_bescom", 1)))
    kinds = {name: f.kind for name, f in got.items() if f.kind}
    assert kinds == {
        "consumer_number": Kind.CONSUMER_NO,
        "consumer_name": Kind.PERSON,
        "service_address": Kind.ADDRESS,
    }


def test_digital_text_is_trusted_at_ninety_five(read):
    got = EB.extract(read(make("bill_bescom", 1)))
    assert {f.confidence for f in got.values() if f.value is not None} == {0.95}
    assert {f.source for f in got.values()} == {Source.deterministic}


def test_text_from_a_scan_is_ocr_rule_and_ninety_percent_of_the_word_confidence(read):
    doc = read(make("bill_bescom", 1))
    page = doc.pages[0]
    scanned = Page(
        1,
        page.text,
        [replace(w, confidence=0.8) for w in page.words],
        True,
    )
    got = EB.extract(RawDocument([scanned]))
    found = [f for f in got.values() if f.value is not None]
    assert {f.source for f in found} == {Source.ocr_rule}
    assert {round(f.confidence, 3) for f in found} == {0.72}


def test_a_blank_document_gives_every_field_as_missing(read_text):
    got = EB.extract(read_text(""))
    assert [f.value for f in got.values()] == [None] * len(EB.fields)
    assert all(f.confidence == 0.0 for f in got.values())


def test_a_document_with_no_pages_is_blank_too():
    assert {f.value for f in EB.extract(RawDocument([])).values()} == {None}


# ---- The board files ----


def test_a_bill_from_a_board_with_no_file_is_read_with_the_common_labels_only(read_text):
    got = EB.extract(read_text("Some Power Co\nConsumer No    6049318275\nDue Date   15-11-2026"))
    assert got["board_name"].value is None
    assert got["consumer_number"].value == "6049318275"
    assert got["due_date"].value == date(2026, 11, 15)


def test_new_board_needs_only_a_yaml_file(copy_boards, read_text):
    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo Vidyut"],
                "labels": {"consumer_number": ["Grahak Kramank"]},
            }
        }
    )
    f = EbBill(boards).extract(read_text("Demo Vidyut\nGrahak Kramank  7700112233"))
    assert f["board_name"].value == "DEMO" and f["consumer_number"].value == "7700112233"
    assert f["state"].value == "Goa"


def test_a_line_of_label_and_value_pairs_is_read_pair_by_pair(copy_boards, read_text):
    # A TSSPDCL-style bill: several "Label: value" pairs on a line, one space apart.
    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo Vidyut"],
                "labels": {
                    "consumer_number": ["USC No"],
                    "bill_date": ["Bill Dt"],
                    "previous_reading": ["Opening KWH"],
                    "current_reading": ["Closing KWH"],
                    "units_consumed": ["Units Billed"],
                    "fixed_charges": ["Customer Charges"],
                    "taxes": ["ED"],
                    "total_amount": ["Net Amount Payable"],
                },
            }
        }
    )
    text = (
        "Demo Vidyut\n"
        "SC No: 104/2231/0087 USC No: 112093847\n"
        "Bill Period: 01/10/2026 - 31/10/2026 Bill Dt: 03/11/2026 Due Date: 17/11/2026\n"
        "Opening KWH: 22150 Closing KWH: 22388 Units Billed: 238\n"
        "Customer Charges: 50.00 Energy Charges: 1118.60 ED: 14.28 "
        "Net Amount Payable: Rs. 1182.88"
    )
    got = {k: f.value for k, f in EbBill(boards).extract(read_text(text)).items()}
    assert got["consumer_number"] == "112093847"
    assert (got["billing_period_start"], got["billing_period_end"]) == (
        date(2026, 10, 1),
        date(2026, 10, 31),
    )
    assert (got["bill_date"], got["due_date"]) == (date(2026, 11, 3), date(2026, 11, 17))
    assert (got["previous_reading"], got["current_reading"], got["units_consumed"]) == (
        22150,
        22388,
        238,
    )
    assert (got["fixed_charges"], got["energy_charges"], got["taxes"]) == (
        Decimal("50.00"),
        Decimal("1118.60"),
        Decimal("14.28"),
    )
    assert got["total_amount"] == Decimal("1182.88")


def test_a_board_that_is_not_listed_is_not_recognised(read_text):
    f = EB.extract(read_text("Demo Vidyut\nGrahak Kramank  7700112233"))
    assert f["board_name"].value is None and f["consumer_number"].value is None


def test_board_labels_are_tried_before_the_common_ones(copy_boards, read_text):
    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo Vidyut"],
                "labels": {"consumer_number": ["Grahak Kramank"]},
            }
        }
    )
    text = "Demo Vidyut\nConsumer No   1111111111\nGrahak Kramank  7700112233"
    assert EbBill(boards).extract(read_text(text))["consumer_number"].value == "7700112233"


def test_the_longest_label_is_tried_first(copy_boards, read_text):
    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo Vidyut"],
                "labels": {"tariff_category": ["Tariff", "Tariff applied now"]},
            }
        }
    )
    text = "Demo Vidyut\nTariff applied now   LT-9\nTariff    HT-1"
    assert EbBill(boards).extract(read_text(text))["tariff_category"].value == "LT-9"


def test_a_board_is_recognised_by_any_of_its_phrases_whatever_the_case_and_spacing(
    copy_boards, read_text
):
    boards = copy_boards(
        extra={
            "demo": {
                "board_name": "DEMO",
                "state": "Goa",
                "recognise": ["Demo Vidyut Vitaran"],
            }
        }
    )
    assert EbBill(boards).extract(read_text("DEMO  VIDYUT\nVITARAN"))["board_name"].value == "DEMO"


def test_the_board_with_most_phrases_found_wins(copy_boards, read_text):
    boards = copy_boards(
        extra={
            "one": {"board_name": "ONE", "state": "A", "recognise": ["Power"]},
            "two": {"board_name": "TWO", "state": "B", "recognise": ["Power", "Grid"]},
        }
    )
    assert EbBill(boards).extract(read_text("Power Grid"))["board_name"].value == "TWO"


@pytest.mark.parametrize(
    "contents",
    [
        "board_name: [unclosed",
        "state: Goa\nrecognise: [X]\n",  # no board_name
        "board_name: X\nstate: Y\nrecognise: [X]\nlabels: {no_such_field: [Q]}\n",
        "board_name: X\nstate: Y\nrecognise: [X]\nnot_charged: [no_such_field]\n",
        "board_name: X\nstate: Y\nrecognise: oops\n",
    ],
)
def test_a_wrong_board_file_is_refused_without_quoting_it(contents, copy_boards, tmp_path):
    boards = copy_boards()
    (boards / "bad.yaml").write_text(contents + "# Asha Rao 0000200432\n", encoding="utf-8")
    with pytest.raises(ValueError) as error:
        EbBill(boards)
    assert "Asha" not in str(error.value) and "0000200432" not in str(error.value)
    assert "bad" in str(error.value)


def test_a_missing_board_folder_is_an_error_not_an_empty_list(tmp_path):
    # Zero boards would read every bill with the common labels only, and say nothing.
    secret = tmp_path / "Asha_Rao_0000200432" / "boards"
    with pytest.raises(ValueError) as error:
        EbBill(secret)
    assert "Asha" not in str(error.value) and "0000200432" not in str(error.value)


def test_an_empty_board_folder_is_allowed(tmp_path, read_text):
    (tmp_path / "boards").mkdir()
    f = EbBill(tmp_path / "boards").extract(read_text("Consumer No  6049318275"))
    assert f["board_name"].value is None and f["consumer_number"].value == "6049318275"


def _config_copy(tmp_path):
    import shutil

    shutil.copytree(CONFIG, tmp_path / "config")
    return tmp_path / "config"


def test_the_handler_reads_the_boards_and_the_language_from_the_folder_it_is_given(
    tmp_path, read_text
):
    config = _config_copy(tmp_path)
    language = config / "languages" / "en.yaml"
    language.write_text(
        language.read_text(encoding="utf-8").replace(
            "Due Date, Last Date", "Zahlungsfrist, Last Date"
        ),
        encoding="utf-8",
    )
    text = "Zahlungsfrist   15-11-2026"
    assert EbBill.from_config(config).extract(read_text(text))["due_date"].value == date(
        2026, 11, 15
    )
    assert EB.extract(read_text(text))["due_date"].value is None, "the packaged file is not changed"


def test_boards_come_from_the_config_folder_not_the_packaged_one(tmp_path, read_text):
    config = _config_copy(tmp_path)
    (config / "boards" / "tangedco.yaml").unlink()
    got = EbBill.from_config(config).extract(read_text("TNPDCL\nConsumer No  6049318275"))
    assert got["board_name"].value is None


def test_a_missing_language_folder_or_a_file_without_bill_labels_is_an_error(tmp_path):
    config = _config_copy(tmp_path)
    with pytest.raises(ValueError):
        EbBill(config / "boards", tmp_path / "nowhere")
    (config / "languages" / "en.yaml").write_text("number_words: {}\nmonths: {}\nlabels: {}\n")
    with pytest.raises(ValueError):
        EbBill.from_config(config)


def test_no_board_name_or_label_is_written_in_the_code():
    root = Path(__file__).parents[2] / "src" / "padpp" / "doctypes"
    code = "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py")).casefold()
    for word in ("bescom", "tangedco", "tnpdcl", "account id", "service connection", "net payable"):
        assert word not in code, word


def test_the_boards_listed_are_both_in_config():
    names = {
        yaml.safe_load(p.read_text())["board_name"] for p in (CONFIG / "boards").glob("*.yaml")
    }
    assert names == {"BESCOM", "TANGEDCO"}


# ---- Charges the board never prints ----


def test_charge_a_board_never_prints_is_not_a_gap(read):  # this board prints a dash for tax
    f = EB.extract(read(make("bill_tangedco", 1)))
    assert f["taxes"].value is None and "taxes" not in gaps(f, EB)


def test_the_board_file_says_which_charges_it_never_prints(read):
    tn = EB.extract(read(make("bill_tangedco", 1)))
    bescom = EB.extract(read(make("bill_bescom", 1)))
    assert EB.not_charged(tn) == {"taxes", "arrears"}
    assert EB.not_charged(bescom) == frozenset()


def test_a_missing_tax_on_a_board_that_charges_it_is_a_gap(read):
    doc = read(make("bill_bescom", 1))
    text = doc.pages[0].text.replace("Tax    ", "Zzz    ")
    stripped = RawDocument([text_page(text)])
    f = EB.extract(stripped)
    assert f["taxes"].value is None and "taxes" in gaps(f, EB)


def with_subsidy(template):
    for seed in range(1, 40):
        s = make(template, seed)
        if s.truth.fields["subsidy"] < 0:
            return s
    raise AssertionError("no seed has a subsidy")


def test_less_line_is_taken_off(read):  # "Less: Govt subsidy 1,035.00"
    s = with_subsidy("bill_tangedco")
    assert "Less:" in read(s).text
    got = EB.extract(read(s))["subsidy"].value
    assert got == s.truth.fields["subsidy"] < 0


def test_a_less_line_of_nothing_is_zero_not_minus_zero(read):
    for seed in range(1, 40):
        s = make("bill_tangedco", seed)
        if s.truth.fields["subsidy"] == 0:
            got = EB.extract(read(s))["subsidy"].value
            assert str(got) == "0.00"
            return
    pytest.fail("no seed without a subsidy")


def test_a_subsidy_printed_with_its_own_minus_sign_stays_negative(read):
    s = with_subsidy("bill_bescom")
    assert EB.extract(read(s))["subsidy"].value == s.truth.fields["subsidy"] < 0


def test_other_charges_on_bescom_is_the_sum_of_its_two_lines(read):
    s = make("bill_bescom", 1)
    assert "P&G Surcharge" in read(s).text and "Fuel Cost Adjustment" in read(s).text
    assert EB.extract(read(s))["other_charges"].value == s.truth.fields["other_charges"]


def test_a_sum_with_a_missing_part_is_missing_not_half_right(read):
    text = read(make("bill_bescom", 1)).pages[0].text.replace("Fuel Cost", "Fuzz Cost")
    f = EB.extract(RawDocument([text_page(text)]))
    assert f["other_charges"].value is None


# ---- The checks ----


def test_units_mismatch():
    issues = EB.check(fields(previous_reading=12600, current_reading=12845, units_consumed=254))
    assert issues == [
        Issue("units_mismatch", ("units_consumed", "previous_reading", "current_reading"))
    ]


def test_matching_units_pass():
    assert EB.check(fields(previous_reading=12600, current_reading=12845, units_consumed=245)) == []


def test_replaced_meter_and_credit_bill_warn_without_crashing():
    assert "meter_went_backwards" in codes(
        EB.check(fields(previous_reading=99980, current_reading=120, units_consumed=140))
    )
    assert codes(
        EB.check(fields(fixed_charges=100, energy_charges=0, taxes=0, total_amount=-250))
    ) == ["total_mismatch"]


def test_a_meter_that_went_backwards_is_one_warning_not_also_a_mismatch():
    got = codes(EB.check(fields(previous_reading=500, current_reading=100, units_consumed=77)))
    assert got == ["meter_went_backwards"]


def test_subsidy_surcharge_and_arrears_count_towards_the_total():
    f = fields(
        fixed_charges=300,
        energy_charges=551,
        taxes=76.59,
        other_charges=33.25,
        subsidy=-960.84,
        total_amount=0,
    )
    assert EB.check(f) == []
    f = fields(energy_charges=100.0, arrears=50.0, total_amount=150.0)
    assert EB.check(f) == []
    f = fields(energy_charges=100.0, arrears=50.0, total_amount=100.0)
    assert codes(EB.check(f)) == ["total_mismatch"]


@pytest.mark.parametrize(
    ("total", "expected"),
    [
        ("1000.00", []),
        ("1000.99", []),
        ("1001.00", []),
        ("1001.01", ["total_mismatch"]),
        ("999.00", []),
        ("998.99", ["total_mismatch"]),
    ],
)
def test_the_total_may_be_a_rupee_out_because_boards_round(total, expected):
    f = fields(energy_charges=1000.0, total_amount=Decimal(total))
    assert codes(EB.check(f)) == expected


def test_a_total_mismatch_names_the_amounts_and_the_total():
    issue = EB.check(fields(fixed_charges=100.0, energy_charges=50.0, total_amount=500.0))[0]
    assert issue.fields == ("fixed_charges", "energy_charges", "total_amount")


def test_nothing_to_add_up_means_no_total_check():
    assert EB.check(fields(total_amount=500.0)) == []
    assert EB.check(fields(energy_charges=500.0)) == []


def test_a_due_date_before_the_bill_date_is_flagged():
    f = fields(bill_date=date(2026, 6, 18), due_date=date(2026, 6, 1))
    assert EB.check(f) == [Issue("due_date_before_bill_date", ("due_date", "bill_date"))]
    assert EB.check(fields(bill_date=date(2026, 6, 18), due_date=date(2026, 6, 18))) == []


def test_a_billing_period_that_runs_backwards_is_flagged():
    f = fields(billing_period_start=date(2026, 6, 17), billing_period_end=date(2026, 5, 17))
    assert EB.check(f) == [
        Issue("billing_period_reversed", ("billing_period_start", "billing_period_end"))
    ]


def test_checks_use_only_the_fields_that_were_found():
    assert EB.check(fields()) == []


def test_a_misread_unit_count_drops_below_the_llm_line_so_it_gets_asked(read):
    got = EB.extract(read(make("bill_bescom", 1)))
    got["units_consumed"] = replace(got["units_consumed"], value=got["units_consumed"].value + 9)
    issues = EB.check(got)
    lowered = after_checks(got, issues)
    assert {"units_consumed", "previous_reading", "current_reading"} <= set(gaps(lowered, EB))
    assert all(lowered[n].confidence < ASK_LLM for n in ("units_consumed",))


# ---- What the handler tells the rest of the service ----


def test_it_is_the_handler_for_electricity_bills():
    assert isinstance(EB, EbBill)
    assert EB.doc_type is DocType.EB_BILL
    assert EB.base_sensitivity is Sensitivity.CONFIDENTIAL
    assert EB.uses_llm is True


def test_its_keywords_come_from_the_language_file():
    assert EB.keywords and all(isinstance(w, int) and w > 0 for w in EB.keywords.values())
    assert "electricity" in EB.keywords


def test_required_and_optional_fields():
    required = {s.name for s in EB.fields if s.required}
    optional = {s.name for s in EB.fields if not s.required}
    assert {"other_charges", "subsidy", "arrears"} <= optional
    assert {"consumer_number", "total_amount", "taxes", "due_date"} <= required


def test_sections_for_a_bill_is_the_whole_text(read):
    doc = read(make("bill_bescom", 1))
    assert EB.sections(doc, ["taxes"]) == [(0, len(doc.text))]
    assert EB.sections(RawDocument([]), ["taxes"]) == []


def test_the_rules_never_hold_a_value_in_a_message(read_text):
    # A bill whose figures are nonsense must not put them in an error.
    got = EB.extract(read_text("Consumer No   Asha Rao 0000200432 ???\nDue Date   99-99-9999"))
    assert got["due_date"].value is None


def test_the_label_finder_is_the_one_the_handler_uses():
    assert find_labelled(page("Due Date   15-11-2026"), ["Due Date"]).raw == "15-11-2026"


def test_no_forbidden_imports_in_doctypes():
    root = Path(__file__).parents[2] / "src" / "padpp" / "doctypes"
    forbidden = re.compile(
        r"^\s*(?:from|import)\s+padpp\.(?:privacy|gateway|storage|api)\b", re.MULTILINE
    )
    for path in root.rglob("*.py"):
        assert not forbidden.search(path.read_text(encoding="utf-8")), path.name


def test_the_made_up_board_of_the_acceptance_test_is_read_from_its_one_file(copy_boards, read):
    # The same board and bill that BILL-2 uses from outside. Here only the rules are tried.
    from tests.acceptance.test_reading import DEMO_BOARD, demo_bill
    from tests.helpers import as_json

    sample = demo_bill(1)
    assert "DEMO" not in {f.value for f in EB.extract(read(sample)).values()}
    handler = EbBill(copy_boards(extra={"demo": DEMO_BOARD}))
    got = {name: as_json(name, f.value) for name, f in handler.extract(read(sample)).items()}
    assert got == sample.truth.fields


def _board_without(copy_boards, key):
    """The Tamil Nadu board file with one key taken out, in a folder of its own."""
    boards = copy_boards()
    path = boards / "tangedco.yaml"
    data = yaml.safe_load(path.read_text())
    del data[key]
    path.write_text(yaml.safe_dump(data))
    return boards


def test_a_dash_is_no_amount_even_when_the_board_file_does_not_say_so(copy_boards, read):
    # Two things keep taxes empty on this bill: the file's not_charged list, and the dash not
    # being a number. Each has its own test, so the list is taken out here.
    handler = EbBill(_board_without(copy_boards, "not_charged"))
    assert handler.extract(read(make("bill_tangedco", 1)))["taxes"].value is None


def test_not_charged_keeps_a_field_empty_even_if_something_looks_like_its_value(
    copy_boards, read_text
):
    boards = copy_boards()
    text = "TNPDCL\nElectricity tax        45.00\nArrears    10.00\nSubsidy   5.00"
    got = EbBill(boards).extract(read_text(text))
    assert got["taxes"].value is None and got["arrears"].value is None
    assert got["subsidy"].value == Decimal("5.00"), "only the listed fields are left empty"
    bare = EbBill(_board_without(copy_boards, "not_charged")).extract(read_text(text))
    assert bare["taxes"].value == Decimal("45.00") and bare["arrears"].value == Decimal("10.00")


@pytest.mark.parametrize(
    "printed",
    [
        "17-07-2026 - 17-09-2026",
        # OCR drops the spaces around a dash. RapidOCR gave exactly this for a scanned bill.
        "17-07-2026-17-09-2026",
        "17-07-2026- 17-09-2026",
        "17-07-2026 -17-09-2026",
    ],
)
def test_a_billing_period_is_read_whether_or_not_there_are_spaces_around_the_dash(printed):
    bill = page(f"Tax invoice for LT current consumption charges\nBill period   {printed}\nkWh")
    found = EB.extract(RawDocument([bill]))
    assert found["billing_period_start"].value == date(2026, 7, 17)
    assert found["billing_period_end"].value == date(2026, 9, 17)
