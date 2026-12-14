"""Made-up electricity bills for two boards, with layouts as different as their real ones.

Both follow a redrawn bill with invented values, listed in docs/test-data.md. BESCOM puts a
line for every charge in one table. The Tamil Nadu one is a set of labelled boxes, as the
board lays it out, with the slab sums done for the reader and left off the page.
"""

import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import partial

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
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
VALUE = ParagraphStyle("value", BODY, alignment=TA_RIGHT)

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


# Price of each unit in a two-month bill, by range. Tariff Order 6 of 2025, with the monthly
# ranges doubled. The last range has no upper end.
_SLABS = [
    (1, 400, "4.95"),
    (401, 500, "6.65"),
    (501, 600, "8.80"),
    (601, 800, "9.95"),
    (801, 1000, "11.05"),
    (1001, None, "12.15"),
]
_FREE_UNITS_LIMIT = 500  # above this many units the state pays for fewer free units


def tn_energy_charge(units: int) -> Decimal:
    """What the units cost before the state's share, each range at its own price."""
    total = Decimal(0)
    for first, last, price in _SLABS:
        used = min(units, last or units) - first + 1
        total += max(0, used) * Decimal(price)
    return to_paise(total)


def tn_free_units_value(units: int) -> Decimal:
    """The state's share, as a positive amount, kept simple.

    Up to 500 units: the first 200 are free, and the state pays 0.25 of the price of each of
    the next 200. Above 500: only 100 are free.
    """
    first_price = Decimal(_SLABS[0][2])
    if units > _FREE_UNITS_LIMIT:
        return to_paise(100 * first_price)
    free, part = min(units, 200), max(0, min(units, 400) - 200)
    return to_paise(free * first_price + part * Decimal("0.25"))


def _box(
    title: str, rows: list[list], widths: list[float], *style: tuple, room: float = 0
) -> Table:
    """A titled box of label and value lines, the way the Tamil Nadu bill draws each part.

    `room` adds empty space at the bottom, so that two boxes in a row can end together.
    """
    cells = [[title] + [""] * (len(widths) - 1), *rows] + ([[""] * len(widths)] if room else [])
    heights = [None] * (len(cells) - 1) + [room or None]
    return Table(
        cells,
        colWidths=widths,
        rowHeights=heights,
        style=TableStyle(
            [
                *PLAIN,
                BOX,
                ("SPAN", (0, 0), (-1, 0)),
                ("FONT", (0, 0), (-1, 0), BOLD, 8.5),
                ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.9, 0.9, 0.9)),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                *style,
            ]
        ),
    )


def _side_by_side(left: partial, right: partial, widths: list[float]) -> Table:
    """Two boxes in a row. The shorter one gets room at the bottom, so both end together."""
    sides = [(box, width) for box, width in zip((left, right), widths, strict=True)]
    lengths = [box().wrap(width, 0)[1] for box, width in sides]
    taller = max(lengths)
    boxes = [box(room=taller - length) for (box, _), length in zip(sides, lengths, strict=True)]
    return table(
        [[boxes[0], "", boxes[1]]],
        [widths[0], WIDTH - sum(widths), widths[1]],
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    )


def tangedco(rng: random.Random) -> tuple[bytes, Truth]:
    customer = people.make_people(rng, 1, "Tamil Nadu")[0]
    # Boards often print names and addresses in capitals. Detectors find these harder.
    name, address = customer.name.upper(), customer.address.upper()
    consumer = people.make_tangedco_consumer(rng)
    section, circle, distribution = people.TN_OFFICES[customer.pincode]
    invoice_number = f"L00{people.digits(rng, 14)}"

    # Two months, starting between June and September. The invoice follows within three days,
    # and the due date is at least five days after the meter card entry.
    month, day = rng.randint(6, 9), rng.randint(1, 28)
    start, end = date(2026, month, day), date(2026, month + 2, day)
    billed = end + timedelta(days=rng.randint(1, 3))
    due = billed + timedelta(days=rng.randint(5, 10))

    # Mostly bills with something to pay. Now and then a small one that the free units cover.
    units = rng.choice(
        [
            rng.randint(64, 199),
            rng.randint(210, 400),
            rng.randint(210, 400),
            rng.randint(401, 500),
            rng.randint(520, 1460),
        ]
    )
    previous = _reading_after(rng, bills=rng.randint(3, 60), units=units)
    load = rng.choice(["1.0", "2.0", "3.0", "4.0", "5.0"] if units > 300 else ["1.0", "2.0", "3.0"])
    max_demand = to_paise(Decimal(load) * rng.randint(30, 90) / 100)

    energy = tn_energy_charge(units)
    # Some homes have not signed up for the free units, or have more than one connection.
    shown_subsidy = tn_free_units_value(units) if rng.random() < 0.7 else Decimal("0.00")
    net = energy - shown_subsidy
    # The bill is paid in whole rupees. The round-off line carries the difference.
    total = net.quantize(Decimal(1), ROUND_HALF_UP) + Decimal("0.00")
    round_off = total - net

    # A deposit of about three months of charges, plus a year's interest at 5.76%.
    opening = max(Decimal(600), (energy * Decimal("1.5") / 100).quantize(Decimal(1)) * 100)
    interest = to_paise(opening * Decimal("0.0576"))

    def day_text(d: date) -> str:
        return d.strftime("%d-%m-%Y")

    place = partial(
        _box,
        "Tax invoice for LT current consumption charges",
        [
            ["Section", section],
            ["Circle", circle],
            ["Distribution", distribution],
            ["Service Connection Number", consumer],
        ],
        [130, 119],
    )
    who = partial(
        _box,
        "Consumer",
        [
            ["Name", name],
            ["Address", text(address, VALUE)],
            ["Invoice No", invoice_number],
            ["Invoice date", day_text(billed)],
        ],
        [70, 171],
    )
    connection = partial(
        _box,
        "Connection",
        [
            ["Tariff applied", "LA1A"],
            ["Sanctioned load", f"{load} KW"],
            ["Phase", "Single phase"],
            ["CT / Non-CT", "Non-CT"],
            ["Solar RTS", "NO"],
            ["Billing cycle", "Bi-Monthly"],
        ],
        [100, 149],
    )
    bill = partial(
        _box,
        "Bill",
        [
            ["Bill period", f"{day_text(start)} - {day_text(end)}"],
            ["Bill amount", f"Rs. {rupees(total, paise=False)}/-"],
            ["Due date", day_text(due)],
        ],
        [80, 161],
    )
    readings = _box(
        "Energy consumption",
        [
            ["", "Reading", "Date", "Status"],
            ["Final reading", rupees(previous + units, paise=False), day_text(end), "Normal"],
            ["Initial reading", rupees(previous, paise=False), day_text(start), "Normal"],
            ["MF", "1", "", ""],
            ["Consumption", str(units), "", ""],
            ["Max demand recorded", f"{max_demand}", "", ""],
        ],
        [150, 120, 120, 115],
        ("FONT", (0, 1), (-1, 1), SANS, 8),
        ("TEXTCOLOR", (0, 1), (-1, 1), colors.Color(0.4, 0.4, 0.4)),
    )
    charges = partial(
        _box,
        "Charges",
        [
            ["Energy charges (HSN 2716)", rupees(energy)],
            ["Fixed charges", "0.00"],
            ["Sub total (a)", rupees(energy)],
            ["Less: Govt subsidy", rupees(shown_subsidy)],
            ["Sub total (b)", rupees(net)],
            ["Electricity tax", "—"],
            ["Other charges (SAC 996912)", "0.00"],
            ["ASD demand", "0.00"],
            ["Round off (g)", rupees(round_off)],
            ["Net payable amount", rupees(total)],
        ],
        [180, 100],
        ("FONT", (0, -1), (-1, -1), BOLD, 9),
        ("LINEABOVE", (0, -1), (-1, -1), 0.5, colors.grey),
    )
    deposit = partial(
        _box,
        "Security deposit",
        [
            ["Balance as of 01-04-2026", rupees(opening)],
            ["Interest credited", rupees(interest)],
            ["Balance as of bill date", rupees(opening + interest)],
            ["MCD", "825.00"],
            ["Advance CC balance", "0.00"],
        ],
        [135, 70],
    )
    notes = _box(
        "Notes",
        [
            [
                text(
                    "Pay the bill by the due date to avoid disconnection (Sec 56(1), Electricity Act 2003).",
                    BODY,
                )
            ],
            [text("Payment after the due date attracts belated payment surcharge.", BODY)],
        ],
        [WIDTH],
        ("ALIGN", (0, 1), (-1, -1), "LEFT"),
    )

    story = [
        text("TNPDCL", TITLE),
        text("Tamil Nadu Power Distribution Corporation Limited", SMALL),
        text("(formerly TANGEDCO)", SMALL),
        Spacer(0, 10),
        _side_by_side(place, who, [250, 241]),
        Spacer(0, 8),
        _side_by_side(connection, bill, [250, 241]),
        Spacer(0, 8),
        readings,
        Spacer(0, 8),
        _side_by_side(charges, deposit, [282, 205]),
        Spacer(0, 8),
        notes,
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
            "fixed_charges": Decimal("0.00"),
            "energy_charges": energy,
            "taxes": None,  # printed as a dash
            "other_charges": Decimal("0.00"),
            "subsidy": -shown_subsidy if shown_subsidy else Decimal("0.00"),
            "arrears": None,  # this layout has no such line
            "total_amount": total,
        },
        pii=[
            ("PERSON", name),
            ("ADDRESS", address),
            ("PINCODE", customer.pincode),
            ("CONSUMER_NO", consumer),
            # The section office serves one town, so it narrows down where the customer lives.
            # The circle and distribution cover a whole district, like the district in a deed.
            ("PLACE", section),
        ],
        # The service code on the "Other charges" line is six digits, like a PIN code.
        lookalikes=[invoice_number, f"Rs. {rupees(total, paise=False)}/-", "996912"],
    )
    return make_pdf(story, "Electricity bill", "NotoSans", MARGIN), truth
