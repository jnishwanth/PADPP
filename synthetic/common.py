"""What the fake documents share: the answer sheet, amounts, fonts and the page footer."""

import io
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate

# Noto, from https://github.com/notofonts. The PDF format's built-in fonts have no ₹ sign,
# and each machine draws them with a different font, so the scans would not be repeatable.
for _family in ("NotoSans", "NotoSerif"):
    for _weight in ("Regular", "Bold"):
        _name = f"{_family}-{_weight}"
        pdfmetrics.registerFont(TTFont(_name, Path(__file__).parent / "fonts" / f"{_name}.ttf"))
    pdfmetrics.registerFontFamily(_family, f"{_family}-Regular", f"{_family}-Bold")

# Printed small on every page, so nobody can mistake a sample for a real document.
FOOTER = "Made-up document for software testing. Every name and number in it is invented."


@dataclass
class Truth:
    """The correct answers for one document."""

    doc_type: str
    fields: dict[str, object]
    pii: list[tuple[str, str]]  # (kind, value), with the value as printed
    lookalikes: list[str]  # printed values that look personal but are not

    def __post_init__(self) -> None:
        # Two people can live at the same PIN code, but the answer is needed only once.
        self.pii = list(dict.fromkeys(self.pii))


def rupees(amount: Decimal | int, paise: bool = True) -> str:
    """1234567 becomes 12,34,567.00: a comma after the last three digits, then every two."""
    whole, _, fraction = f"{abs(amount):.2f}".partition(".")
    thousands, rest = whole[:-3], whole[-3:]
    thousands = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", thousands)
    text = f"{thousands},{rest}" if thousands else rest
    return ("-" if amount < 0 else "") + text + (f".{fraction}" if paise else "")


_ONES = [
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
]
_TENS = ["Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
_GROUPS = ((10_000_000, "Crore"), (100_000, "Lakh"), (1_000, "Thousand"), (100, "Hundred"))


def in_words(number: int) -> str:
    """1234567 becomes Twelve Lakh Thirty Four Thousand Five Hundred and Sixty Seven."""
    if number < 20:
        return _ONES[number]
    if number < 100:
        tens, ones = divmod(number, 10)
        return _TENS[tens - 2] + (f" {_ONES[ones]}" if ones else "")
    size, name = next(group for group in _GROUPS if number >= group[0])
    count, rest = divmod(number, size)
    joiner = " and " if rest < 100 else " "
    return f"{in_words(count)} {name}" + (joiner + in_words(rest) if rest else "")


def text(words: str, style: ParagraphStyle) -> Paragraph:
    """A paragraph that wraps. Characters such as & in P&G are printed as they are."""
    return Paragraph(escape(words), style)


# Called once for each page, after the whole document is laid out, so that it can say
# "sheet 2 of 3". It gets the page's canvas, the page number and the number of pages.
Stamp = Callable[[Canvas, int, int], None]


def _stamping(stamp: Stamp) -> type[Canvas]:
    """A canvas that keeps every page until the last, so each can be stamped with the total."""

    class StampedCanvas(Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._finished_pages = []

        def showPage(self):
            self._finished_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            pages = self._finished_pages
            for number, state in enumerate(pages, 1):
                self.__dict__.update(state)
                stamp(self, number, len(pages))
                super().showPage()
            super().save()

    return StampedCanvas


def make_pdf(
    story: list[Flowable],
    title: str,
    font: str,
    margin: float,
    stamp: Stamp | None = None,
    bottom: float = 42,
) -> bytes:
    """Lay the story out on A4 pages. The same story always gives the same bytes.

    A stamp is drawn on every page, in the bottom margin. `bottom` must leave room for it.
    """

    def footer(canvas, doc):
        canvas.setFont(f"{font}-Regular", 6.5)
        canvas.setFillGray(0.45)
        canvas.drawString(margin, 24, FOOTER)
        canvas.drawRightString(A4[0] - margin, 24, f"Page {doc.page}")

    file = io.BytesIO()
    SimpleDocTemplate(
        file,
        pagesize=A4,
        title=title,
        invariant=1,  # fixes the dates and ids that reportlab would otherwise make up
        leftMargin=margin,
        rightMargin=margin,
        topMargin=42,
        bottomMargin=bottom,
    ).build(
        story,
        onFirstPage=footer,
        onLaterPages=footer,
        canvasmaker=_stamping(stamp) if stamp else Canvas,
    )
    return file.getvalue()
