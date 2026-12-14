"""Made-up electricity bills for two boards, with layouts as different as their real ones.

BESCOM follows the redrawn bill described in docs/test-data.md: labels beside values, and a
line for every charge. No reliable source shows a TANGEDCO bill, so that layout is our own:
labels above values, charges worked out in slabs, and no fixed charge or tax.
"""

import random
from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Spacer, Table, TableStyle

from synthetic import people
from synthetic.common import Truth, make_pdf, rupees, text

SANS, BOLD = "NotoSans-Regular", "NotoSans-Bold"
MARGIN = 45
WIDTH = 505  # A4 is 595 points wide

BODY = ParagraphStyle("body", fontName=SANS, fontSize=9, leading=12)
SMALL = ParagraphStyle("small", BODY, fontSize=8, leading=11, alignment=TA_CENTER)
HEADING = ParagraphStyle("heading", BODY, fontName=BOLD, fontSize=10, leading=14, spaceAfter=4)
TITLE = ParagraphStyle("title", BODY, fontName=BOLD, fontSize=15, leading=20, alignment=TA_CENTER)

GRID = ("GRID", (0, 0), (-1, -1), 0.5, colors.grey)
BOX = ("BOX", (0, 0), (-1, -1), 0.8, colors.black)
PLAIN = [
    ("FONT", (0, 0), (-1, -1), SANS, 9),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ("TOPPADDING", (0, 0), (-1, -1), 2.5),
    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
]
HEADER_ROW = [
    ("FONT", (0, 0), (-1, 0), BOLD, 9),
    ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.9, 0.9, 0.9)),
]


def table(rows: list, widths: list[float], *style: tuple) -> Table:
    return Table(rows, colWidths=widths, style=TableStyle([*PLAIN, *style]))


def to_paise(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)


def _reading_after(rng: random.Random, bills: int, units: int) -> int:
    """A meter reading that fits a home using about this much in each earlier bill."""
    return bills * units + rng.randint(0, units)


def _unpaid(rng: random.Random, charges: Decimal) -> Decimal:
    """Arrears: part of one earlier bill, or up to two of them, at about the same usage."""
    return to_paise(charges * rng.randint(30, 210) / 100)


def bescom(rng: random.Random) -> tuple[bytes, Truth]:
    customer = people.make_people(rng, 1, "Karnataka")[0]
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
    previous = _reading_after(rng, bills=rng.randint(3, 60), units=units)

    fixed = to_paise(load * 150)
    energy = to_paise(units * Decimal("5.80"))
    pension = to_paise(units * Decimal("0.35"))
    fuel_rate = Decimal(rng.choice(["0.00", "0.17", "0.26", "0.41"]))
    fuel = to_paise(units * fuel_rate)
    tax = to_paise((fixed + energy) * Decimal("0.09"))
    current = fixed + energy + pension + fuel + tax
    subsidy = _gruha_jyothi(rng, units, current)
    arrears = _unpaid(rng, current) if rng.random() < 0.4 else Decimal("0.00")
    total = current + subsidy + arrears

    def day_text(d: date) -> str:
        return d.strftime("%d-%m-%Y")

    bill_details = table(
        [
            ["RR No.", rr_number],
            ["Account ID", account],
            ["Bill No.", bill_number],
            ["Billing period", f"{day_text(start)} to {day_text(end)}"],
            ["Bill date", day_text(billed)],
            ["Due date", day_text(due)],
            ["Disconnection date", day_text(disconnect)],
        ],
        [92, 138],
    )
    customer_details = table(
        [
            ["Name", customer.name],
            ["Address", text(customer.address, BODY)],
            ["Type", "Domestic"],
            ["Tariff", "LT-1"],
            ["Sanctioned load (kW)", f"{load:.2f}"],
            ["Meter No.", meter],
        ],
        [102, 173],
    )
    readings = table(
        [
            ["Description", "Date", "kWh meter", "kVAh meter", "MD meter", "PF"],
            [
                "Present reading",
                day_text(end),
                rupees(previous + units, paise=False),
                "—",
                f"{load * Decimal('0.6'):.2f}",
                "—",
            ],
            ["Previous reading", day_text(start), rupees(previous, paise=False), "—", "", ""],
            ["Difference", "", str(units), "—", "", ""],
            ["Meter constant", "", "1", "", "", ""],
            ["Net consumption", "", str(units), "", "", ""],
        ],
        [125, 80, 90, 80, 80, 50],
        GRID,
        *HEADER_ROW,
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
    )
    charges = table(
        [
            ["Description", "Amount (₹)"],
            [f"Fixed charges: {load} kW at ₹150 per kW", rupees(fixed)],
            [f"Energy charges: {units} kWh at ₹5.80", rupees(energy)],
            [f"P&G surcharge: {units} kWh at ₹0.35", rupees(pension)],
            [f"Fuel cost adjustment (FPPCA): {units} kWh at ₹{fuel_rate}", rupees(fuel)],
            ["Tax", rupees(tax)],
            ["Current bill amount", rupees(current)],
            ["GoK subsidy (Gruha Jyothi)", rupees(subsidy)],
            ["Arrears", rupees(arrears)],
            ["Net payable amount", rupees(total)],
        ],
        [385, 120],
        BOX,
        *HEADER_ROW,
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LINEABOVE", (0, 6), (-1, 6), 0.5, colors.grey),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black),
        ("FONT", (0, 6), (-1, 6), BOLD, 9),
        ("FONT", (0, -1), (-1, -1), BOLD, 11),
    )

    story = [
        text("BESCOM", TITLE),
        text("Bangalore Electricity Supply Company Limited", SMALL),
        text("(Wholly owned by the Government of Karnataka)", SMALL),
        Spacer(0, 10),
        text("Electricity Bill", HEADING),
        table(
            [["Bill", "Name and address"], [bill_details, customer_details]],
            [230, 275],
            GRID,
            *HEADER_ROW,
            ("LEFTPADDING", (0, 1), (-1, 1), 0),
            ("RIGHTPADDING", (0, 1), (-1, 1), 0),
        ),
        Spacer(0, 14),
        text("Meter readings", HEADING),
        readings,
        Spacer(0, 14),
        text("Your detailed bill", HEADING),
        charges,
        Spacer(0, 14),
        text("For billing questions, call 1912 or contact your sub-division.", BODY),
    ]
    truth = Truth(
        doc_type="EB_BILL",
        fields={
            "board_name": "BESCOM",
            "state": "Karnataka",
            "consumer_number": account,
            "consumer_name": customer.name,
            "service_address": customer.address,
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
            ("PERSON", customer.name),
            ("ADDRESS", customer.address),
            ("PINCODE", customer.pincode),
            ("CONSUMER_NO", account),
            ("CONSUMER_NO", rr_number),
            ("METER_NO", meter),
        ],
        lookalikes=[bill_number],
    )
    return make_pdf(story, "Electricity bill", "NotoSans", MARGIN), truth


def _gruha_jyothi(rng: random.Random, units: int, current: Decimal) -> Decimal:
    """Karnataka pays for a home's usual units, if it has signed up and uses 200 or fewer."""
    if units > 200 or rng.random() < 0.3:
        return Decimal("0.00")
    eligible = rng.randint(60, 200)
    return -to_paise(current * min(units, eligible) / units)


# First unit, last unit and price. Invented, in the rising steps Tamil Nadu uses.
_SLABS = [
    (1, 400, "4.80"),
    (401, 500, "6.45"),
    (501, 600, "8.55"),
    (601, 800, "9.65"),
    (801, 1000, "10.70"),
    (1001, 9999, "11.80"),
]


def tangedco(rng: random.Random) -> tuple[bytes, Truth]:
    customer = people.make_people(rng, 1, "Tamil Nadu")[0]
    # Boards often print names and addresses in capitals. Detectors find these harder.
    name, address = customer.name.upper(), customer.address.upper()
    consumer = people.make_tangedco_consumer(rng)
    meter = people.make_meter(rng)
    bill_number = f"00{people.digits(rng, 10)}"

    month = rng.randint(1, 9)
    start = date(2026, month, 1)
    end = date(2026, month + 1, monthrange(2026, month + 1)[1])
    billed = end + timedelta(days=rng.randint(1, 6))
    due = billed + timedelta(days=20)

    units = rng.choice([rng.randint(64, 99), rng.randint(130, 480), rng.randint(520, 1460)])
    previous = _reading_after(rng, bills=rng.randint(3, 60), units=units)

    slabs = []
    for first, last, price in _SLABS:
        used = min(units, last) - first + 1
        if used > 0:
            slabs.append((first, first + used - 1, used, price, to_paise(used * Decimal(price))))
    energy = sum(amount for *_, amount in slabs)
    # The state pays for a home's first 100 units, but only on one connection.
    free = rng.random() < 0.7
    subsidy = -to_paise(min(units, 100) * Decimal(_SLABS[0][2])) if free else Decimal("0.00")
    # This board prints the line only when something is owed.
    arrears = _unpaid(rng, energy) if rng.random() < 0.4 else None
    total = energy + subsidy + (arrears or 0)

    def day_text(d: date) -> str:
        return d.strftime("%d/%m/%Y")

    label_row = ("FONT", (0, 0), (-1, 0), SANS, 8)
    centred = ("ALIGN", (0, 0), (-1, -1), "CENTER")
    key_details = table(
        [
            ["Consumer No", "Bill No", "Bill Date", "Due Date"],
            [consumer, bill_number, day_text(billed), day_text(due)],
        ],
        [WIDTH / 4] * 4,
        GRID,
        *HEADER_ROW,
        label_row,
        centred,
        ("FONT", (0, 1), (-1, 1), BOLD, 10),
    )
    customer_details = table(
        [
            ["Name", name, "Tariff", "LA1A"],
            ["Address", text(address, BODY), "Phase", "Single"],
            ["Mobile No", customer.phone, "Meter No", meter],
        ],
        [60, 265, 60, 120],
        BOX,
    )
    readings = table(
        [
            ["Previous Reading", "Present Reading", "Units Consumed"],
            [str(previous), str(previous + units), str(units)],
        ],
        [WIDTH / 3] * 3,
        GRID,
        *HEADER_ROW,
        label_row,
        centred,
    )
    slab_table = table(
        [["From Unit", "To Unit", "Units", "Rate (Rs.)", "Amount (Rs.)"]]
        + [
            [str(a), str(b), str(used), price, rupees(amount)]
            for a, b, used, price, amount in slabs
        ],
        [WIDTH / 5] * 5,
        GRID,
        *HEADER_ROW,
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
    )
    total_rows = [["Energy Charges", rupees(energy)], ["Less: Govt. Subsidy", rupees(subsidy)]]
    if arrears is not None:
        total_rows.append(["Arrears", rupees(arrears)])
    total_rows.append(["Total Amount Payable", rupees(total)])
    totals = table(
        total_rows,
        [385, 120],
        BOX,
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.black),
        ("FONT", (0, -1), (-1, -1), BOLD, 11),
    )

    story = [
        text("TANGEDCO", TITLE),
        text("Tamil Nadu Generation and Distribution Corporation Limited", SMALL),
        text("LT CURRENT CONSUMPTION CHARGES BILL", SMALL),
        Spacer(0, 12),
        key_details,
        Spacer(0, 10),
        customer_details,
        Spacer(0, 14),
        text(f"Billing Period {day_text(start)} to {day_text(end)} (two months)", HEADING),
        readings,
        Spacer(0, 14),
        text("Charges by slab", HEADING),
        slab_table,
        Spacer(0, 14),
        totals,
        Spacer(0, 14),
        text("Pay on or before the due date to avoid disconnection.", BODY),
    ]
    truth = Truth(
        doc_type="EB_BILL",
        fields={
            "board_name": "TANGEDCO",
            "state": "Tamil Nadu",
            "consumer_number": consumer,
            "consumer_name": name,
            "service_address": address,
            "billing_period_start": start,
            "billing_period_end": end,
            "bill_date": billed,
            "due_date": due,
            "units_consumed": units,
            "previous_reading": previous,
            "current_reading": previous + units,
            "tariff_category": "LA1A",
            "fixed_charges": None,
            "energy_charges": energy,
            "taxes": None,
            "other_charges": None,
            "subsidy": subsidy,
            "arrears": arrears,
            "total_amount": total,
        },
        pii=[
            ("PERSON", name),
            ("ADDRESS", address),
            ("PINCODE", customer.pincode),
            ("CONSUMER_NO", consumer),
            ("METER_NO", meter),
            ("PHONE", customer.phone),
        ],
        lookalikes=[bill_number],
    )
    return make_pdf(story, "Electricity bill", "NotoSans", MARGIN), truth
