"""A made-up BESCOM bill: a line for every charge in one table."""

import random
from datetime import date, timedelta
from decimal import Decimal

from reportlab.lib import colors
from reportlab.platypus import Spacer

from synthetic import people
from synthetic.bills import (
    BODY,
    BOLD,
    BOX,
    GRID,
    HEADER_ROW,
    HEADING,
    MARGIN,
    SMALL,
    TITLE,
    reading_after,
    table,
    to_paise,
    unpaid,
)
from synthetic.common import Truth, make_pdf, rupees, text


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
