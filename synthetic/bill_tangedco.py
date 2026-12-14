"""A made-up Tamil Nadu bill: a set of labelled boxes, as the board lays it out, with the slab
sums done for the reader and left off the page."""

import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import partial

from reportlab.lib import colors
from reportlab.platypus import Spacer

from synthetic import people
from synthetic.bills import (
    BODY,
    BOLD,
    MARGIN,
    SANS,
    SMALL,
    TITLE,
    VALUE,
    WIDTH,
    box,
    reading_after,
    side_by_side,
    to_paise,
)
from synthetic.common import Truth, make_pdf, rupees, text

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
    previous = reading_after(rng, bills=rng.randint(3, 60), units=units)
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
        box,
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
        box,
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
        box,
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
        box,
        "Bill",
        [
            ["Bill period", f"{day_text(start)} - {day_text(end)}"],
            ["Bill amount", f"Rs. {rupees(total, paise=False)}/-"],
            ["Due date", day_text(due)],
        ],
        [80, 161],
    )
    readings = box(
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
        box,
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
        box,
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
    notes = box(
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
        side_by_side(place, who, [250, 241]),
        Spacer(0, 8),
        side_by_side(connection, bill, [250, 241]),
        Spacer(0, 8),
        readings,
        Spacer(0, 8),
        side_by_side(charges, deposit, [282, 205]),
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
