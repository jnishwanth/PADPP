"""Made-up electricity bills for two boards, with layouts as different as their real ones.

This file holds what both boards share. Each board's own bill is in bill_bescom.py and
bill_tangedco.py. Both follow layouts listed in docs/test-data.md.
"""

import random
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import partial

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, Table, TableStyle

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


def day_text(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def to_paise(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)


def reading_after(rng: random.Random, bills: int, units: int) -> int:
    """A meter reading that fits a home using about this much in each earlier bill."""
    return bills * units + rng.randint(0, units)


def unpaid(rng: random.Random, charges: Decimal) -> Decimal:
    """Arrears: part of one earlier bill, or up to two of them, at about the same usage."""
    return to_paise(charges * rng.randint(30, 210) / 100)


def box(
    title: str | Paragraph, rows: list[list], widths: list[float], *style: tuple, room: float = 0
) -> Table:
    """A titled box of label and value lines, as either board's bill draws its parts.

    A title that is a Paragraph wraps, and keeps its own style.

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


def side_by_side(left: partial, right: partial, widths: list[float]) -> Table:
    """Two boxes in a row. The shorter one gets room at the bottom, so both end together."""
    sides = list(zip((left, right), widths, strict=True))
    lengths = [make().wrap(width, 0)[1] for make, width in sides]
    taller = max(lengths)
    boxes = [make(room=taller - length) for (make, _), length in zip(sides, lengths, strict=True)]
    return table(
        [[boxes[0], "", boxes[1]]],
        [widths[0], WIDTH - sum(widths), widths[1]],
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    )
