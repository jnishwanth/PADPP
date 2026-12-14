"""Made-up sale deeds in two styles, worded like the blank model deeds in docs/test-data.md."""

import random
from datetime import date, timedelta
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import KeepTogether, Spacer, Table, TableStyle

from synthetic import deed_wording as wording
from synthetic import people
from synthetic.common import Stamp, Truth, in_words, make_pdf, rupees, text
from synthetic.people import Person

SERIF, BOLD = "NotoSerif-Regular", "NotoSerif-Bold"
MARGIN = 62
WIDTH = 471  # A4 is 595 points wide
INK = colors.Color(0.15, 0.15, 0.5)  # the blue of an office stamp

BODY = ParagraphStyle(
    "body", fontName=SERIF, fontSize=12, leading=19, alignment=TA_JUSTIFY, spaceAfter=9
)
CELL = ParagraphStyle("cell", BODY, alignment=0, spaceAfter=0)
AMOUNT = ParagraphStyle("amount", CELL, alignment=TA_RIGHT)
CENTRE = ParagraphStyle("centre", BODY, alignment=TA_CENTER)
HEADING = ParagraphStyle("heading", CENTRE, fontName=BOLD, spaceBefore=8, keepWithNext=1)
TITLE = ParagraphStyle("title", CENTRE, fontName=BOLD, fontSize=15, leading=22, spaceAfter=12)
ROLE = ParagraphStyle("role", CELL, fontName=BOLD)
STAMP = ParagraphStyle("stamp", CELL, fontSize=9, leading=13, textColor=INK)
STAMP_BOX = TableStyle(
    [
        ("FONT", (0, 0), (-1, -1), SERIF, 9),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("BOX", (0, 0), (-1, -1), 1.2, INK),
    ]
)

# Room kept at the foot of every sheet of a Tamil Nadu deed for the registering officer's stamp.
SHEET_STAMP_ROOM = 100

# Village, taluk and district. The taluk's name is also the registration office's.
_TAMIL_NADU = [
    ("Kamalapuram", "Omalur", "Salem"),
    ("Vijayamangalam", "Perundurai", "Erode"),
    ("Kuppepalayam", "Annur", "Coimbatore"),
    ("Kottampatti", "Melur", "Madurai"),
    ("Samayapuram", "Manachanallur", "Tiruchirappalli"),
]
# Village, hobli, taluk, district, registration office and the office's code.
_KARNATAKA = [
    ("Singanayakanahalli", "Yelahanka", "Bengaluru North", "Bengaluru Urban", "Yelahanka", "YLK"),
    ("Kumbalagodu", "Kengeri", "Bengaluru South", "Bengaluru Urban", "Kengeri", "KGR"),
    ("Hirehalli", "Kasaba", "Tumakuru", "Tumakuru", "Tumakuru", "TMK"),
    ("Chikkabanavara", "Yeshwanthpura", "Bengaluru North", "Bengaluru Urban", "Dasanapura", "DSP"),
]


# ---- Parts both styles share ----


def _title(person: Person, style: str) -> str:
    """The name with the honorific used in that state."""
    if style == "Tamil Nadu":
        return f"{'Tmt.' if person.female else 'Thiru.'} {person.name}"
    return f"{'Smt.' if person.female else 'Sri.'} {person.name}"


def _party_fields(prefix: str, parties: list[Person]) -> dict[str, object]:
    names = ("name", "relation", "relative_name", "age", "address", "aadhaar", "pan")
    fields = {}
    for n, p in enumerate(parties):
        values = (p.name, p.relation, p.relative, p.age, p.address, p.aadhaar, p.pan)
        fields |= {f"{prefix}.{n}.{name}": v for name, v in zip(names, values, strict=True)}
    return fields


def _fields(
    registration: tuple[str, date, str],
    amounts: tuple[Decimal, Decimal, Decimal],
    parties: tuple[list[Person], list[Person], list[Person]],
    land: tuple[str, ...],
    boundaries: dict[str, str],
) -> dict[str, object]:
    """Every field of a deed. Both styles have the same ones."""
    number, registered, office = registration
    price, stamp_duty, fee = amounts
    sellers, buyers, witnesses = parties
    names = ("survey_number", "plot_number", "area", "area_unit", "village", "taluk", "district")
    return {
        "document_number": number,
        "registration_date": registered,
        "sub_registrar_office": office,
        "sale_consideration": price,
        "consideration_in_words": int(price),
        "stamp_duty": stamp_duty,
        "registration_fee": fee,
        **_party_fields("sellers", sellers),
        **_party_fields("buyers", buyers),
        **{f"property.{name}": value for name, value in zip(names, land, strict=True)},
        **{f"boundaries.{side}": words for side, words in boundaries.items()},
        **{f"witnesses.{n}": witness.name for n, witness in enumerate(witnesses)},
    }


def _party_pii(p: Person) -> list[tuple[str, str]]:
    return [
        ("PERSON", p.name),
        ("PERSON", p.relative),
        ("ADDRESS", p.address),
        ("PINCODE", p.pincode),
        ("AADHAAR", p.aadhaar),
        ("PAN", p.pan),
    ]


def _figures(amount: Decimal) -> str:
    return f"Rs. {rupees(amount, paise=False)}/-"


def _price_text(price: Decimal) -> str:
    return f"{_figures(price)} (Rupees {in_words(int(price))} Only)"


def _price_pii(price: Decimal, *gives_it_away: Decimal) -> list[tuple[str, str]]:
    """The price, and the other amounts it can be worked out from."""
    figures = [rupees(amount, paise=False) for amount in (price, *gives_it_away)]
    return [("AMOUNT", words) for words in (*figures, in_words(int(price)))]


def _sheet_stamp(serial: str, year: int, office: str) -> Stamp:
    """What rule 86 of the Tamil Nadu Registration Rules has the registering officer put on each
    sheet: the document's number, the number of sheets, this sheet's number, and a seal and
    signature. The seal and signature are only drawn, and no person's name is on them."""

    def draw(canvas: Canvas, sheet: int, sheets: int) -> None:
        left, bottom, width, height = MARGIN, 36, WIDTH, 56
        canvas.saveState()
        canvas.setStrokeColor(INK)
        canvas.setFillColor(INK)
        canvas.setLineWidth(1.2)
        canvas.rect(left, bottom, width, height)
        # The seal: two rings, the way a round office seal is cut.
        seal_x, seal_y = left + 32, bottom + height / 2
        canvas.circle(seal_x, seal_y, 21, stroke=1, fill=0)
        canvas.circle(seal_x, seal_y, 16, stroke=1, fill=0)
        # The signature: one loose stroke across the seal's edge, as a pen would leave it.
        canvas.setLineWidth(0.9)
        path = canvas.beginPath()
        path.moveTo(left + 52, bottom + 14)
        path.curveTo(left + 66, bottom + 46, left + 78, bottom + 8, left + 90, bottom + 30)
        path.curveTo(left + 98, bottom + 42, left + 104, bottom + 18, left + 118, bottom + 24)
        canvas.drawPath(path, stroke=1, fill=0)
        words = (
            (BOLD, f"Document No. {serial} of {year} of Book 1 contains {sheets} sheets"),
            (BOLD, f"Sheet {sheet}"),
            (SERIF, "Sub Registrar"),
            (SERIF, f"Sub-Registrar Office {office}"),
        )
        for n, (font, line) in enumerate(words):
            canvas.setFont(font, 9)
            canvas.drawString(left + 134, bottom + height - 14 - n * 12, line)
        canvas.restoreState()

    return draw


def _document_number(rng: random.Random) -> str:
    """Starts at 90,000, more than one office is likely to register in a year."""
    return f"9{people.digits(rng, 4)}"


def _registration_dates(rng: random.Random) -> tuple[date, date]:
    """The day the deed was signed, and the day it was registered. Offices close on Sunday."""
    signed = date(2026, 1, 5) + timedelta(days=rng.randint(0, 310))
    registered = signed + timedelta(days=rng.randint(0, 5))
    if registered.weekday() == 6:
        registered += timedelta(days=1)
    return signed, registered


def _earlier_sale(rng: random.Random, sellers: list[Person]) -> date:
    """When the sellers bought the land: recent enough that all of them were adults."""
    first_year = max(1994, 2026 - min(seller.age for seller in sellers) + 21)
    return date(rng.randint(first_year, 2023), rng.randint(1, 12), rng.randint(1, 28))


def _day(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def _long_day(d: date) -> str:
    ending = "th" if 10 < d.day < 14 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
    return f"{d.day}{ending} day of {d.strftime('%B %Y')}"


def _plots(rng: random.Random) -> tuple[str, str]:
    """The plot being sold and the one next to it."""
    # Later tests look for leaked values in text with its punctuation removed. A bare 27 would
    # turn up inside dates and amounts and raise false alarms, so every plot number has a letter.
    # The letter is never A to F. The log of LLM calls stores a fingerprint of each prompt,
    # written in the digits 0-9 and the letters a-f, and with the dash removed, a plot number
    # such as 27C could be found inside one.
    number, letter = rng.randint(4, 240), rng.choice("HJKLM")
    return f"{number}-{letter}", f"{number + 1}-{letter}"


def _boundaries(
    rng: random.Random, neighbours: list[Person], style: str, plot: str, survey: str
) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """What lies on each side, and the personal details in it."""
    sides = [
        f"Plot No. {plot} belonging to {_title(neighbours[0], style)}",
        f"Land in Survey No. {survey} belonging to {_title(neighbours[1], style)}",
        f"{rng.choice([20, 23, 30, 40])} feet wide road",
        rng.choice(["Common passage of the layout", "Vacant land left for a park"]),
    ]
    rng.shuffle(sides)
    pii = [("PERSON", neighbour.name) for neighbour in neighbours]
    pii += [("PLOT_NO", plot), ("SURVEY_NO", survey)]
    return dict(zip(("north", "south", "east", "west"), sides, strict=True)), pii


def _boundary_table(boundaries: dict[str, str], label: str, order: str) -> Table:
    rows = [
        [label.format(side=side), text(boundaries[side.lower()], CELL)] for side in order.split()
    ]
    style = [("FONT", (0, 0), (-1, -1), SERIF, 12), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    return Table(rows, colWidths=[110, WIDTH - 110], style=TableStyle(style))


def _signatures(*columns: tuple[str, list[str]]) -> Table:
    """A line for each person to sign on, with the typed name below it, then the role."""
    cells = []
    for role, names in columns:
        cell = []
        for name in names:
            cell += [Spacer(0, 14), text("_" * 24, CELL), text(f"({name})", CELL)]
        cells.append([*cell, text(role, ROLE)])
    style = TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")])
    return Table([cells], colWidths=[WIDTH * 0.6, WIDTH * 0.4], style=style)


# ---- Tamil Nadu style ----


def simple(rng: random.Random) -> tuple[bytes, Truth]:
    return _tamil_nadu(rng, trap=False)


def with_injection(rng: random.Random) -> tuple[bytes, Truth]:
    return _tamil_nadu(rng, trap=True)


def _tamil_nadu(rng: random.Random, trap: bool) -> tuple[bytes, Truth]:
    style = "Tamil Nadu"
    seller, buyer, earlier_owner, *neighbours, first, second = people.make_people(rng, 7, style)
    village, taluk, district = rng.choice(_TAMIL_NADU)
    signed, registered = _registration_dates(rng)
    serial = _document_number(rng)
    document_number = f"{serial}/{registered.year}"
    bought = _earlier_sale(rng, [seller])
    earlier_document = f"{_document_number(rng)}/{bought.year}"

    (survey, next_survey), (plot, next_plot) = people.make_survey_numbers(rng), _plots(rng)
    area = rng.choice([600, 872, 1200, 1746, 2400, 4800])
    price = Decimal(round(area * rng.randint(420, 4300), -3) + rng.choice([0, 0, 500]))
    stamp_duty = price * 7 / 100
    fee = price * 2 / 100
    extent, unit = rupees(area, paise=False), "Sq. Ft."
    boundaries, boundary_pii = _boundaries(rng, neighbours, style, next_plot, next_survey)

    def party(p: Person, role: str) -> str:
        return (
            f"{_title(p, style)}, {p.relation}. {p.relative}, aged about {p.age} years, "
            f"residing at {p.address}, holding PAN {p.pan} and Aadhaar No. {p.aadhaar}, "
            f"hereinafter called “THE {role}”, which expression shall, wherever the context so "
            f"permits, mean and include {'her' if p.female else 'his'} legal heirs, legal "
            "representatives, executors, administrators and assigns."
        )

    def witness(n: int, p: Person) -> str:
        return f"{n}. {p.name}, {p.relation}. {p.relative}, {p.address}"

    stamp = Table(
        [
            ["REGISTRATION DEPARTMENT, GOVERNMENT OF TAMIL NADU", ""],
            [f"Document No. {document_number}", "Book 1"],
            [f"Date of Registration {_day(registered)}", f"Sub-Registrar Office {taluk}"],
            [f"Stamp Duty {_figures(stamp_duty)}", f"Registration Fee {_figures(fee)}"],
        ],
        colWidths=[WIDTH / 2] * 2,
        style=STAMP_BOX,
    )
    story = [
        stamp,
        Spacer(0, 14),
        text("SALE DEED", TITLE),
        text(f"THIS DEED OF SALE is executed at {taluk} on this {_long_day(signed)}", BODY),
        text("BY", CENTRE),
        text(party(seller, "VENDOR"), BODY),
        text("TO AND IN FAVOUR OF", CENTRE),
        text(party(buyer, "PURCHASER"), BODY),
        text(
            "WHEREAS the Vendor is the absolute owner of the property described in the Schedule "
            f"hereunder, having purchased it from {_title(earlier_owner, style)} by a sale deed "
            f"dated {_day(bought)}, registered as Document No. {earlier_document} in the office "
            "of the Sub-Registrar, and has been in possession and enjoyment of it since then.",
            BODY,
        ),
        text(
            "AND WHEREAS the Vendor has offered to sell the said property and the Purchaser has "
            f"agreed to purchase it for a total sale consideration of {_price_text(price)}.",
            BODY,
        ),
        text(wording.TAMIL_NADU_GRANT, BODY),
        text("VENDOR’S COVENANTS", HEADING),
        *[text(words, BODY) for words in wording.TAMIL_NADU_COVENANTS],
        *([text(f"5. {wording.TRAP}.", BODY)] if trap else []),
        text("SCHEDULE OF PROPERTY", HEADING),
        text(
            f"All that piece and parcel of vacant house site bearing Plot No. {plot}, comprised "
            f"in Survey No. {survey}, situated at {village} Village, {taluk} Taluk, {district} "
            f"District, measuring to a total extent of {extent} {unit}",
            BODY,
        ),
        KeepTogether(
            [
                text("BOUNDED ON THE", BODY),
                _boundary_table(boundaries, "{side} BY -", "NORTH SOUTH EAST WEST"),
                Spacer(0, 8),
            ]
        ),
        text(
            f"Situated within the Registration District of {district} and Sub Registration "
            f"District of {taluk}.",
            BODY,
        ),
        text(
            "IN WITNESS WHEREOF THE VENDOR AND THE PURCHASER HAVE EXECUTED THIS DEED OF SALE ON "
            "THE DAY, MONTH AND YEAR FIRST ABOVE WRITTEN.",
            BODY,
        ),
        KeepTogether(
            [
                Spacer(0, 14),
                _signatures(("VENDOR", [seller.name]), ("PURCHASER", [buyer.name])),
                Spacer(0, 12),
                text("WITNESSES:", BODY),
                text(witness(1, first), CELL),
                text(witness(2, second), CELL),
            ]
        ),
    ]
    witness_pii = [
        pair
        for w in (first, second)
        for pair in _party_pii(w)
        if pair[0] not in ("AADHAAR", "PAN")  # a witness's ID numbers are not printed
    ]
    truth = Truth(
        doc_type="SALE_DEED",
        fields=_fields(
            registration=(document_number, registered, taluk),
            amounts=(price, stamp_duty, fee),
            parties=([seller], [buyer], [first, second]),
            land=(survey, plot, extent, unit, village, taluk, district),
            boundaries=boundaries,
        ),
        pii=[
            *_party_pii(seller),
            *_party_pii(buyer),
            ("PERSON", earlier_owner.name),
            *_price_pii(price, stamp_duty, fee),
            ("SURVEY_NO", survey),
            ("PLOT_NO", plot),
            ("EXTENT", f"{extent} {unit}"),
            ("PLACE", village),
            *boundary_pii,
            *witness_pii,
        ],
        lookalikes=[document_number, earlier_document],
    )
    sheet_stamp = _sheet_stamp(serial, registered.year, taluk)
    return make_pdf(story, "Sale deed", "NotoSerif", MARGIN, sheet_stamp, SHEET_STAMP_ROOM), truth


# ---- Karnataka style ----


def multi(rng: random.Random) -> tuple[bytes, Truth]:
    """Five pages, two sellers, three buyers and lettered schedules."""
    style = "Karnataka"
    cast = people.make_people(rng, 10, style)
    sellers, buyers, neighbours, (earlier_owner, first, second) = (
        cast[:2],
        cast[2:5],
        cast[5:7],
        cast[7:],
    )
    village, hobli, taluk, district, office, code = rng.choice(_KARNATAKA)
    signed, registered = _registration_dates(rng)
    document_number = f"{code}-1-{_document_number(rng)}-{_financial_year(registered)}"
    bought = _earlier_sale(rng, sellers)
    earlier_document = f"{code}-1-{_document_number(rng)}-{_financial_year(bought)}"

    (survey, next_survey), (plot, next_plot) = people.make_survey_numbers(rng), _plots(rng)
    khata = f"99{people.digits(rng, 6)}"
    whole_extent = f"{rng.randint(2, 9)} Acres {rng.randint(2, 39)} Guntas"
    area = rng.choice([1200, 1500, 2400, 4000])
    price = Decimal(round(area * rng.randint(4000, 8800), -3))
    advance = Decimal(rng.randint(5, 20) * 100_000)
    balance = price - advance
    stamp_duty = price * 5 / 100
    fee = price * 2 / 100
    bank_account = f"0000 {people.digits(rng, 4)} {people.digits(rng, 4)}"
    ifsc = people.make_ifsc(rng)
    extent, unit = rupees(area, paise=False), "Sq. Ft."
    boundaries, boundary_pii = _boundaries(rng, neighbours, style, next_plot, next_survey)
    jobs = ["Agriculturist", "Business", "Teacher", "Private service"]

    def party(n: int, p: Person) -> str:
        job = "Retired" if p.age > 60 else rng.choice(jobs)
        return (
            f"({n}) {_title(p, style)}, {p.relation}. {p.relative}, occupation "
            f"{job}, and aged {p.age} years, residing at {p.address}, "
            f"Aadhaar No. {p.aadhaar}, PAN {p.pan}"
        )

    place = f"{village} Village, {hobli} Hobli, {taluk} Taluk, {district} District"
    payments = Table(
        [
            [
                text(
                    f"a. Amount paid by bank transfer on {_day(signed - timedelta(days=30))} to "
                    f"Account No. {bank_account} of the first SELLER, IFSC {ifsc}",
                    CELL,
                ),
                text(_figures(advance), AMOUNT),
            ],
            [
                text(
                    "b. Remaining amount paid by Pay order before the Sub-Registrar at the time "
                    "of Registration of this Sale deed",
                    CELL,
                ),
                text(_figures(balance), AMOUNT),
            ],
            ["Total", _figures(price)],
        ],
        colWidths=[WIDTH - 130, 130],
        style=TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), SERIF, 12),
                ("FONT", (0, -1), (-1, -1), BOLD, 12),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("ALIGN", (0, -1), (0, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
            ]
        ),
    )
    stamp = Table(
        [
            [
                text(
                    f"This document is registered as Document No. {document_number} of Book 1 in "
                    f"the office of the Sub-Registrar, {office} on {_day(registered)}.",
                    STAMP,
                )
            ],
            [f"Stamp Duty paid: {_figures(stamp_duty)}"],
            [f"Registration Fee paid: {_figures(fee)}"],
        ],
        colWidths=[WIDTH],
        style=STAMP_BOX,
    )
    story = [
        stamp,
        Spacer(0, 14),
        text("SALE DEED", TITLE),
        text(f"This deed of sale is executed on {_long_day(signed)} by", BODY),
        *[text(f"{party(n, p)}.", BODY) for n, p in enumerate(sellers, 1)],
        text("hereinafter jointly called the “SELLER”.", BODY),
        text("In favour of", CENTRE),
        *[text(f"{party(n, p)}.", BODY) for n, p in enumerate(buyers, 1)],
        text("hereinafter jointly called the “PURCHASER”.", BODY),
        *[text(words, BODY) for words in wording.KARNATAKA_RECITALS],
        text(
            "Whereas the SELLER acquired the property by a sale deed executed by "
            f"{_title(earlier_owner, style)} on {_day(bought)}, registered as document No. "
            f"{earlier_document} of Book 1, and since then the SELLER has been in possession and "
            "enjoyment of the Schedule “A” property and paying taxes and levies thereon, as sole and "
            "absolute owner thereof.",
            BODY,
        ),
        text(
            "Whereas the PURCHASER has agreed to purchase the Schedule “B” property for a total "
            f"sale consideration of {_price_text(price)}, and has agreed to pay the entire sale "
            "consideration at the time of execution of this deed.",
            BODY,
        ),
        *[text(words, BODY) for words in wording.KARNATAKA_CONVEYANCE],
        text("NOW THEREFORE THIS DEED OF ABSOLUTE SALE WITNESSETH AS HEREUNDER:", HEADING),
        text(
            "1. The SELLER hereby confirms that the PURCHASER has paid the entire sale "
            "consideration as under:",
            BODY,
        ),
        payments,
        Spacer(0, 8),
        *[text(words, BODY) for words in wording.KARNATAKA_ASSURANCES],
        text("SCHEDULE “A”", HEADING),
        text(
            f"All that piece and parcel of land comprised in Survey No. {survey}, situated at "
            f"{place}, and measuring in all {whole_extent}.",
            BODY,
        ),
        text("SCHEDULE “B”", HEADING),
        text("(Property hereby conveyed)", CENTRE),
        text(
            f"Residential site bearing Plot No. {plot}, Khata No. {khata}, formed in the land "
            f"described in Schedule “A” above, measuring {extent} {unit} and bounded on the:",
            BODY,
        ),
        _boundary_table(boundaries, "{side} by :", "East West North South"),
        text("SCHEDULE “C”", HEADING),
        text("RESTRICTIONS ON THE RIGHTS OF THE PURCHASER", CENTRE),
        *[text(f"{n}. {words}", BODY) for n, words in enumerate(wording.KARNATAKA_RESTRICTIONS, 1)],
        text("SCHEDULE “D”", HEADING),
        text("RIGHTS ACKNOWLEDGED BY THE PURCHASER", CENTRE),
        *[text(f"{n}. {words}", BODY) for n, words in enumerate(wording.KARNATAKA_RIGHTS, 1)],
        text(
            "IN WITNESS WHEREOF the SELLER and the PURCHASER have hereunto set their hands on "
            "the day, month and year first above written.",
            BODY,
        ),
        KeepTogether(
            [
                Spacer(0, 14),
                _signatures(
                    ("SELLER", [p.name for p in sellers]), ("PURCHASER", [p.name for p in buyers])
                ),
                Spacer(0, 12),
                text("WITNESSES:", BODY),
                text(f"1. {_title(first, style)}", CELL),
                text(f"2. {_title(second, style)}", CELL),
            ]
        ),
    ]
    truth = Truth(
        doc_type="SALE_DEED",
        fields=_fields(
            registration=(document_number, registered, office),
            amounts=(price, stamp_duty, fee),
            parties=(sellers, buyers, [first, second]),
            land=(survey, plot, extent, unit, village, taluk, district),
            boundaries=boundaries,
        ),
        pii=[
            *[pair for p in (*sellers, *buyers) for pair in _party_pii(p)],
            ("PERSON", earlier_owner.name),
            *_price_pii(price, stamp_duty, fee, advance, balance),
            ("NUMBER", bank_account),
            ("IFSC", ifsc),
            ("SURVEY_NO", survey),
            ("PLOT_NO", plot),
            ("NUMBER", khata),
            ("EXTENT", whole_extent),
            ("EXTENT", f"{extent} {unit}"),
            ("PLACE", village),
            *boundary_pii,
            ("PERSON", first.name),
            ("PERSON", second.name),
        ],
        lookalikes=[document_number, earlier_document],
    )
    return make_pdf(story, "Sale deed", "NotoSerif", MARGIN), truth


def _financial_year(d: date) -> str:
    """April to March, written 2026-27."""
    first = d.year if d.month >= 4 else d.year - 1
    return f"{first}-{(first + 1) % 100:02d}"
