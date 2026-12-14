"""A made-up notification from the Government of Karnataka, laid out the way a real one is.

The layout follows the English part of a real notification, listed in docs/test-data.md: the
state's name, the number on the left and the secretariat's address with the date on the right,
an underlined "NOTIFICATION", numbered clauses, and the post of the officer who signs. The real
one names the officer, has the state emblem and sits under the gazette's masthead. We leave all
three out. The subject is our own and has nothing to do with the real change it was drawn from.

It must contain nothing personal: no names, phone numbers or addresses, only a job title.
Later tests use it as the one document that may be sent to an outside LLM as it is.
"""

import random
import string
from datetime import date, timedelta

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from synthetic.common import Truth, make_pdf, text

SERIF, BOLD = "NotoSerif-Regular", "NotoSerif-Bold"
MARGIN = 62
WIDTH = 459  # A4 is 595 points wide, and the text sits 6 points inside each margin

BODY = ParagraphStyle(
    "body", fontName=SERIF, fontSize=11.5, leading=18, alignment=TA_JUSTIFY, spaceAfter=8
)
OPENING = ParagraphStyle("opening", BODY, firstLineIndent=26)
CLAUSE = ParagraphStyle(
    "clause", BODY, leftIndent=44, bulletIndent=26, bulletFontName=SERIF, bulletFontSize=11.5
)
CENTRE = ParagraphStyle("centre", BODY, alignment=TA_CENTER, spaceAfter=0)
STATE = ParagraphStyle("state", CENTRE, fontName=BOLD, fontSize=13, spaceAfter=6)
HEADING = ParagraphStyle("heading", CENTRE, fontName=BOLD, spaceBefore=8, spaceAfter=10)
SUBJECT = ParagraphStyle("subject", BODY, fontName=BOLD, alignment=0)
# The block with the order and the officer's post sits in the right half of the page.
SIGNED = ParagraphStyle("signed", CENTRE, leftIndent=230, leading=17)

AUTHORITY = "GOVERNMENT OF KARNATAKA"
# The secretariat, where the department sits. The street line is left out, because the real
# one is named after a person and this notice must name no one.
ADDRESS = "Karnataka Government Secretariat,<br/>Multi-storied Building,<br/>Bangalore, dated: "

# Title, opening paragraph and instructions.
_SUBJECTS = [
    (
        "Recording of boundaries and extent in property documents",
        (
            "It has been noticed that documents are being presented with boundaries left blank or "
            "with the extent given in more than one unit. This leads to mistakes in the index and to "
            "repeated visits by the public. The following instructions are issued so that every "
            "document describes the property completely."
        ),
        [
            (
                "The boundaries on all four sides shall be written in full before the document is "
                "taken up for registration."
            ),
            "The extent shall be given in one unit throughout the document.",
            (
                "A document returned for correction shall be taken up again on the same day, without "
                "a fresh token."
            ),
        ],
    ),
    (
        "Online booking of time slots for registration",
        (
            "To reduce waiting time, time slots for registration shall be booked online in all "
            "offices from the first working day of next month. Counters for persons who cannot book "
            "online shall continue to work as before."
        ),
        [
            (
                "Each slot shall be of fifteen minutes, and one document shall be taken up in each "
                "slot."
            ),
            (
                "One counter in every office shall be kept for senior citizens and persons with "
                "disabilities."
            ),
            "A slot may be changed once, up to the evening before the visit, without any charge.",
        ],
    ),
    (
        "Waiting rooms and drinking water in all offices",
        (
            "Members of the public have asked for a place to sit and for drinking water while "
            "they wait. Every office shall therefore make the following arrangements, using the "
            "space and the funds it already has."
        ),
        [
            "A waiting room with seats for at least twenty persons shall be kept clean and open.",
            "Drinking water shall be placed near the entrance and checked every morning.",
            "A board shall show the token number now being called.",
        ],
    ),
]


def _reference(rng: random.Random, year: int) -> str:
    """RD for the Revenue Department, then a file number and a made-up office code."""
    return f"RD/{rng.randint(10, 99)}/{''.join(rng.choices(string.ascii_uppercase, k=4))}/{year}"


def circular(rng: random.Random) -> tuple[bytes, Truth]:
    title, opening, instructions = rng.choice(_SUBJECTS)
    issued = date(2026, 2, 2) + timedelta(days=rng.randint(0, 300))
    issued -= timedelta(days=max(0, issued.weekday() - 4))  # offices issue these on weekdays
    reference = _reference(rng, issued.year)
    earlier = _reference(rng, issued.year - 2)

    story = [
        text(AUTHORITY, STATE),
        Table(
            [
                [
                    text(f"No: {reference}", ParagraphStyle("left", BODY, alignment=0)),
                    Paragraph(ADDRESS + issued.strftime("%d-%m-%Y"), CENTRE),
                ]
            ],
            colWidths=[190, WIDTH - 190],
            style=TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            ),
        ),
        Spacer(0, 12),
        Paragraph("<u>NOTIFICATION</u>", HEADING),
        # A real notification has no title line, so the title stands as its subject.
        text(f"Subject: {title}", SUBJECT),
        text(f"Reference: Earlier Notification No. {earlier}", BODY),
        text(
            "In exercise of the powers conferred by the Registration Act, 1908 (Central Act 16 "
            "of 1908), the Government of Karnataka hereby issues the following instructions. "
            + opening,
            OPENING,
        ),
        *[
            Paragraph(f"{words}", CLAUSE, bulletText=f"{n})")
            for n, words in enumerate(instructions, 1)
        ],
        text(
            "This notification shall come into effect at once. All Sub-Registrars shall follow "
            "it and shall display a copy of it on the office notice board.",
            OPENING,
        ),
        Spacer(0, 14),
        Paragraph("By Order and in the name of the<br/>Governor of Karnataka,", SIGNED),
        Spacer(0, 34),  # where the signature would be
        Paragraph("Deputy Secretary to Government,<br/>Revenue Department", SIGNED),
    ]
    truth = Truth(
        doc_type="PUBLIC_NOTICE",
        fields={
            "title": title,
            "issuing_authority": AUTHORITY,
            "date": issued,
            "reference_number": reference,
            "summary": None,
        },
        pii=[],
        lookalikes=[reference, earlier],
    )
    return make_pdf(story, "Notification", "NotoSerif", MARGIN), truth
