"""A made-up BESCOM bill, laid out the way the board prints it.

The layout follows a college's real bills (2022 to 2024, a high-voltage tariff), and the lines
and prices follow a redrawn home bill. Both are listed in docs/test-data.md.
"""

import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import partial

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, Spacer

from synthetic import people
from synthetic.bills import (
    BODY,
    BOLD,
    GRID,
    HEADER_ROW,
    HEADING,
    MARGIN,
    SMALL,
    TITLE,
    VALUE,
    box,
    reading_after,
    side_by_side,
    table,
    to_paise,
    unpaid,
)
from synthetic.common import Truth, in_words, make_pdf, rupees, text

GSTN = ParagraphStyle("gstn", SMALL, fontSize=9.5, leading=13)
NEFT_TITLE = ParagraphStyle("neft title", BODY, fontName=BOLD, fontSize=8.5, leading=11)
WORDS = ParagraphStyle("words", VALUE, fontName=BOLD)

# The labels of the top row, with the widths that keep each on one line.
_TOP_ROW = [
    ("RR No.", 55),
    ("Account ID", 64),
    ("Bill No.", 64),
    ("Billing Period", 110),
    ("Bill Date", 60),
    ("Due Date", 60),
    ("Disconnection Date", 92),
]


def _day(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def bescom(rng: random.Random) -> tuple[bytes, Truth]:
    customer = people.make_people(rng, 1, "Karnataka")[0]
    # Boards print names and addresses in capitals, as the real bills do.
    name, address = customer.name.upper(), customer.address.upper()
    account = people.make_bescom_account(rng)
    rr_number = people.make_bescom_rr_number(rng)
    meter = people.make_meter(rng)
    bill_number = f"00{people.digits(rng, 8)}"

    # The rates below are for April 2026 to March 2027, so every bill falls inside that year.
    month, day = rng.randint(5, 11), rng.randint(1, 28)
    start, end = date(2026, month - 1, day), date(2026, month, day)
    billed = end + timedelta(days=1)
    due = billed + timedelta(days=15)
    disconnect = due + timedelta(days=15)

    # Homes that use more have a bigger connection, in kilowatts.
    least, most, loads = rng.choice([(38, 99, (1, 2)), (100, 240, (2, 3)), (241, 940, (5, 7))])
    units, load = rng.randint(least, most), Decimal(rng.choice(loads))
    previous = reading_after(rng, bills=rng.randint(3, 60), units=units)

    fixed = to_paise(load * 150)
    energy = to_paise(units * Decimal("5.80"))
    pension = to_paise(units * Decimal("0.35"))
    fuel_rate = Decimal(rng.choice(["0.00", "0.17", "0.26", "0.41"]))
    fuel = to_paise(units * fuel_rate)
    tax = to_paise((fixed + energy) * Decimal("0.09"))
    current = fixed + energy + pension + fuel + tax
    subsidy = _gruha_jyothi(rng, units, current)
    arrears = unpaid(rng, current) if rng.random() < 0.4 else Decimal("0.00")
    # The bill is paid in whole rupees: 50 paise and above go up, less is dropped. The
    # rounding line carries the difference, so the total can be 0.50 away from the sum.
    exact = current + subsidy + arrears
    total = exact.quantize(Decimal(1), ROUND_HALF_UP) + Decimal("0.00")
    rounding = total - exact

    # The board's own details. None of them belongs to the customer. Interest on late payment
    # and on tax is 0.00 on every bill, so no answer holds it.
    gstin = people.make_gstin(rng, people.make_pan(rng), state_code="29")
    office = f"ZS{people.digits(rng, 2)}"
    ifsc = people.make_ifsc(rng)
    # The real bill ends the bank account number with the customer's Account ID, so the whole
    # number names the customer.
    neft_account = f"ZB{people.digits(rng, 4)}{account}"

    top_row = table(
        [
            [label for label, _ in _TOP_ROW],
            [rr_number, account, bill_number, f"{_day(start)} - {_day(end)}"]
            + [_day(d) for d in (billed, due, disconnect)],
        ],
        [width for _, width in _TOP_ROW],
        GRID,
        ("FONT", (0, 0), (-1, 0), BOLD, 8),
        ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.9, 0.9, 0.9)),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
    )
    # The name stands on its own line and the address wraps under it, with no labels of their
    # own. The type, tariff and load sit in a column beside them.
    who = [text("Name & Address:", BODY), text(name, BODY), text(address, BODY)]
    connection = table(
        [
            ["Type", "Domestic"],
            ["Tariff", "LT-1"],
            ["Sanctioned Load (kW)", f"{load:.2f}"],
        ],
        [150, 90],
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
    )
    who_row = table(
        [[who, connection]],
        [255, 250],
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (0, 0), 16),
    )
    readings = table(
        [
            ["Description", "Date", "KWH Meter", "KVAH Meter", "MD Meter", "PF"],
            [
                "Present Reading",
                _day(end),
                rupees(previous + units, paise=False),
                "—",
                f"{load * Decimal('0.6'):.2f}",
                "—",
            ],
            ["Previous Reading", _day(start), rupees(previous, paise=False), "—", "", ""],
            ["Difference", "", str(units), "—", "", ""],
            ["Meter Constant", "", "1", "", "", ""],
            ["Consumption", "", str(units), "", "", ""],
            ["Less/Add Consumption", "", "0", "", "", ""],
            ["Net Consumption", "", str(units), "", "", ""],
        ],
        [125, 80, 90, 80, 80, 50],
        GRID,
        *HEADER_ROW,
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
    )

    transfer = partial(
        box,
        Paragraph("Details for NEFT/RTGS, This Bill Payment Only", NEFT_TITLE),
        [
            ["Beneficiary Name", "BESCOM"],
            ["Account Number", neft_account],
            ["Bank", "Example Bank"],
            ["Branch", "Central Branch"],
            ["IFSC", ifsc],
            ["Amount", rupees(total)],
        ],
        [92, 98],
    )
    charges = partial(
        box,
        "Your Detailed Bill",
        [
            ["Description", "Amount (Rs.)"],
            [f"Fixed Charges: {load} kW at Rs 150 per kW", rupees(fixed)],
            [f"Energy Charges: {units} kWh at Rs 5.80", rupees(energy)],
            [f"P&G Surcharge: {units} kWh at Rs 0.35", rupees(pension)],
            [f"Fuel Cost Adjustment (FPPCA): {units} kWh at Rs {fuel_rate}", rupees(fuel)],
            ["Interest on Revenue", "0.00"],
            ["Interest on Tax", "0.00"],
            ["Tax", rupees(tax)],
            ["Current Bill Amount", rupees(current)],
            ["GoK subsidy (Gruha Jyothi)", rupees(subsidy)],
            ["Arrears", rupees(arrears)],
            ["Bill Rounding Adjustment", rupees(rounding)],
            ["Net Payable Amount", rupees(total)],
        ],
        [225, 75],
        ("FONT", (0, 1), (-1, 1), BOLD, 8.5),
        ("FONT", (0, 9), (-1, 9), BOLD, 9),
        ("LINEABOVE", (0, 9), (-1, 9), 0.5, colors.grey),
        ("FONT", (0, -1), (-1, -1), BOLD, 9),
        ("LINEABOVE", (0, -1), (-1, -1), 0.5, colors.grey),
    )

    story = [
        text("Bangalore Electricity Supply Company Limited", TITLE),
        text("(Wholly Owned Government of Karnataka Undertaking)", SMALL),
        text(f"BESCOM GSTN No: {gstin}", GSTN),
        text(
            f"Office of the Asst. Executive Engineer (Ele.), O&M Sub-division - {office}",
            ParagraphStyle("office", SMALL, alignment=TA_CENTER),
        ),
        Spacer(0, 10),
        top_row,
        Spacer(0, 10),
        who_row,
        Spacer(0, 12),
        text(f"Meter Readings for Meter ID {meter}", HEADING),
        readings,
        Spacer(0, 14),
        side_by_side(transfer, charges, [190, 300]),
        Spacer(0, 6),
        text(f"Rupees {in_words(int(total))} Only", WORDS),
    ]
    truth = Truth(
        doc_type="EB_BILL",
        fields={
            "board_name": "BESCOM",
            "state": "Karnataka",
            "consumer_number": account,
            "consumer_name": name,
            "service_address": address,
            "billing_period_start": start,
            "billing_period_end": end,
            "bill_date": billed,
            "due_date": due,
            "units_consumed": units,
            "previous_reading": previous,
            "current_reading": previous + units,
            "tariff_category": "LT-1",
            "fixed_charges": fixed,
            "energy_charges": energy,
            "taxes": tax,
            "other_charges": pension + fuel,
            "subsidy": subsidy,
            "arrears": arrears,
            "total_amount": total,
        },
        pii=[
            ("PERSON", name),
            ("ADDRESS", address),
            ("PINCODE", customer.pincode),
            ("CONSUMER_NO", account),
            ("CONSUMER_NO", neft_account),
            ("CONSUMER_NO", rr_number),
            ("METER_NO", meter),
        ],
        # The GSTIN and the IFSC are the board's, and the same for every customer it serves, so
        # they cannot point to a person.
        lookalikes=[bill_number, gstin, ifsc],
    )
    return make_pdf(story, "Electricity bill", "NotoSans", MARGIN), truth


def _gruha_jyothi(rng: random.Random, units: int, current: Decimal) -> Decimal:
    """Karnataka pays for a home's usual units, if it has signed up and uses 200 or fewer."""
    if units > 200 or rng.random() < 0.3:
        return Decimal("0.00")
    eligible = rng.randint(60, 200)
    return -to_paise(current * min(units, eligible) / units)
