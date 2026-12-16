"""Bills from boards with no board file are read with the common labels of config/languages.

Each wording here was found in a DEV bill of samples/layouts/ (files 01 to 05), written by an
agent that never saw the code. The TEST bills (06 to 10) and the held-out bill were never looked
at for this: they measure the result. A wording is added only if any board could print it.
"""

from datetime import date
from decimal import Decimal

import pytest

from tests.doctypes.test_bill_layouts import read


@pytest.mark.parametrize(
    "label",
    [
        "Service Connection No.",  # dev 02
        "Account No.",  # dev 04
    ],
)
def test_more_ways_to_label_the_consumer_number(label):
    assert read([(50, label), (250, "0000284519")])["consumer_number"] == "0000284519"


def test_last_date_for_payment_is_the_due_date():  # dev 02
    assert read([(50, "Last Date for Payment"), (250, "27-11-2026")])["due_date"] == date(
        2026, 11, 27
    )


@pytest.mark.parametrize(
    "start,end",
    [
        ("Reading From", "Reading To"),  # dev 02
        ("Bill Period from", "Bill Period to"),  # dev 03, dev 05
        ("Billing Period Start", "Billing Period End"),  # dev 04
    ],
)
def test_more_ways_to_label_the_billing_period(start, end):
    got = read([(50, start), (250, "09-10-2026")], [(50, end), (250, "08-11-2026")])
    assert (got["billing_period_start"], got["billing_period_end"]) == (
        date(2026, 10, 9),
        date(2026, 11, 8),
    )


@pytest.mark.parametrize(
    "label",
    [
        "Net Amount Payable",  # dev 01
        "Total Bill Amount",  # dev 02
    ],
)
def test_more_ways_to_label_the_total(label):
    assert read([(50, label), (300, "1,341.32")])["total_amount"] == Decimal("1341.32")


def test_a_fixed_or_minimum_charge_is_the_fixed_charge():  # dev 05
    assert read([(50, "Fixed / Minimum Charge"), (300, "58.00")])["fixed_charges"] == Decimal(
        "58.00"
    )


def test_a_government_duty_is_a_tax():  # dev 05
    assert read([(50, "Govt. Duty / Electricity Duty"), (300, "48.78")])["taxes"] == Decimal(
        "48.78"
    )


def test_a_plain_address_label_gives_the_service_address():  # dev 02, 03, 04, 05
    got = read([(50, "Address"), (200, "House No. 118, Shastri Nagar, Meerut, 250003")])
    assert got["service_address"] == "House No. 118, Shastri Nagar, Meerut, 250003"


@pytest.mark.parametrize(
    "tariff",
    [
        "LT I Residential",  # dev 01
        "LT-I (A) Domestic",  # dev 02
        "LT-1A Domestic",  # dev 03
        "LMV-1 Domestic Light, Fan & Power",  # dev 04
        "Domestic (Rural)",  # dev 05
    ],
)
def test_a_tariff_may_be_written_in_words(tariff):
    assert read([(50, "Tariff Category"), (250, tariff)])["tariff_category"] == tariff


def test_a_tariff_is_still_never_a_neighbouring_heading():
    got = read([(50, "Tariff Category"), (250, "Bill Date")], [(250, "18-06-2026")])
    assert got["tariff_category"] is None


def test_category_is_a_tariff_label_and_so_never_an_address():  # dev 02, dev 05
    got = read(
        [(50, "Address"), (300, "Category")],
        [(50, "H.No. 4-17/3, Road No. 5"), (300, "LT-I (A) Domestic")],
    )
    assert got["tariff_category"] == "LT-I (A) Domestic"
    assert got["service_address"] != "Category"


# ---- A board with no board file: its name and state from the bill's own header ----


def test_the_short_name_in_brackets_after_the_full_name_is_the_board():  # dev 01
    got = read(
        [(50, "Maharashtra State Electricity Distribution Co. Ltd.")],
        [(50, "(MSEDCL) - Government of Maharashtra Undertaking")],
    )
    assert (got["board_name"], got["state"]) == ("MSEDCL", "Maharashtra")


def test_the_short_name_on_the_same_line_counts_too():  # dev 03, dev 04
    got = read([(50, "KERALA STATE ELECTRICITY BOARD LIMITED  (KSEB)")])
    assert (got["board_name"], got["state"]) == ("KSEB", "Kerala")


def test_a_word_in_brackets_that_is_not_the_names_initials_is_no_board():
    got = read([(50, "BILL FOR ELECTRICITY SUPPLY ( ORIGINAL )")], [(50, "(LT) Domestic")])
    assert got["board_name"] is None


def test_the_state_may_come_from_the_service_address():
    got = read(
        [(50, "Some Power Distribution Company Limited")],
        [(50, "Service Address"), (250, "12 MG Road, Raipur, Chhattisgarh - 492001")],
    )
    assert got["state"] == "Chhattisgarh"


def test_a_board_or_state_still_missing_is_asked_of_the_llm():
    from padpp.confidence import gaps
    from tests.doctypes.test_bill_layouts import EB, doc

    fields = EB.extract(doc([(50, "Consumer No"), (250, "0000284519")]))
    assert {"board_name", "state"} <= set(gaps(fields, EB))


def test_the_service_address_names_the_state_before_the_letterhead():
    """A letterhead may give the head office, in another state; the supply is where the service
    address is."""
    got = read(
        [(50, "Some Power Distribution Company Limited, Head Office: Mumbai, Maharashtra")],
        [(50, "Service Address"), (250, "Plot 4, Sector 21, Gandhinagar, Gujarat - 382021")],
    )
    assert got["state"] == "Gujarat"
