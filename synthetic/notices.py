"""A made-up circular from a registration department.

It must contain nothing personal: no names, phone numbers or addresses, only a job title.
Later tests use it as the one document that may be sent to an outside LLM as it is.
"""

import random
from datetime import date, timedelta

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Spacer, Table, TableStyle

from synthetic.common import Truth, make_pdf, text

SANS, BOLD = "NotoSans-Regular", "NotoSans-Bold"
MARGIN = 62
WIDTH = 459  # A4 is 595 points wide, and the text sits 6 points inside each margin

BODY = ParagraphStyle(
    "body", fontName=SANS, fontSize=10.5, leading=16, alignment=TA_JUSTIFY, spaceAfter=10
)
HEADING = ParagraphStyle("heading", BODY, fontName=BOLD, alignment=TA_CENTER, fontSize=13)
SUBJECT = ParagraphStyle("subject", BODY, fontName=BOLD, alignment=0)
RIGHT = ParagraphStyle("right", BODY, alignment=TA_RIGHT)

_AUTHORITIES = [
    "Registration Department, Government of Tamil Nadu",
    "Department of Stamps and Registration, Government of Karnataka",
]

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
        "Display of the fee table in all offices",
        (
            "Members of the public have asked that fees be shown clearly at every office. A printed "
            "table of fees shall therefore be displayed at the entrance and beside every counter, in "
            "the regional language and in English."
        ),
        [
            (
                "The table shall show the rate of stamp duty and the registration fee for each type "
                "of document."
            ),
            "No amount other than those in the table shall be collected.",
            "A receipt shall be given for every payment, including payments made online.",
        ],
    ),
]


def circular(rng: random.Random) -> tuple[bytes, Truth]:
    authority = rng.choice(_AUTHORITIES)
    title, opening, instructions = rng.choice(_SUBJECTS)
    issued = date(2026, 2, 2) + timedelta(days=rng.randint(0, 300))
    issued -= timedelta(days=max(0, issued.weekday() - 4))  # offices issue these on weekdays
    reference = f"{rng.randint(101, 99999)}/{rng.choice('CEK')}{rng.randint(1, 4)}/{issued.year}"
    earlier = f"{rng.randint(101, 99999)}/{rng.choice('CEK')}{rng.randint(1, 4)}/{issued.year - 2}"

    story = [
        text(authority, HEADING),
        text("CIRCULAR", HEADING),
        Table(
            [[f"Circular No. {reference}", f"Date: {issued.strftime('%d-%m-%Y')}"]],
            colWidths=[WIDTH / 2] * 2,
            style=TableStyle(
                [
                    ("FONT", (0, 0), (-1, -1), SANS, 10.5),
                    ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            ),
        ),
        Spacer(0, 12),
        text(f"Subject: {title}", SUBJECT),
        text(f"Reference: Earlier Circular No. {earlier}", BODY),
        text(opening, BODY),
        *[text(f"{n}. {words}", BODY) for n, words in enumerate(instructions, 1)],
        text(
            "These instructions come into force at once. All Sub-Registrars shall follow them and "
            "shall display a copy of this circular on the office notice board.",
            BODY,
        ),
        Spacer(0, 30),
        text("Inspector General of Registration", RIGHT),
        Spacer(0, 12),
        text("Copy to: All District Registrars and Sub-Registrars", BODY),
    ]
    truth = Truth(
        doc_type="PUBLIC_NOTICE",
        fields={
            "title": title,
            "issuing_authority": authority,
            "date": issued,
            "reference_number": reference,
            "summary": None,
        },
        pii=[],
        lookalikes=[reference, earlier],
    )
    return make_pdf(story, "Circular", "NotoSans", MARGIN), truth
