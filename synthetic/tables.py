"""A made-up customer list in Excel, with personal columns and a free-text notes column."""

import io
import random
from datetime import date, datetime, timedelta

import xlsxwriter

from synthetic import people
from synthetic.common import Truth

# Each column and the kind of personal data it holds. "ref2" holds PANs: the heading gives no
# hint, so only the values can show that the column is personal. Notes is free text, where only
# some rows mention someone.
COLUMNS = {
    "S.No": None,
    "Customer Name": "PERSON",
    "Aadhaar": "AADHAAR",
    "ref2": "PAN",
    "Mobile": "PHONE",
    "Email": "EMAIL",
    "Address": "ADDRESS",
    "Consumer No": "CONSUMER_NO",
    "IFSC": "IFSC",
    "GSTIN": "GSTIN",
    "Category": None,
    "Connected On": None,
    "Units": None,
    "Amount Due": None,
    "Notes": None,
}
_WIDTHS = [6, 26, 17, 13, 14, 34, 78, 18, 14, 19, 13, 14, 9, 13, 62]


def customers(rng: random.Random) -> tuple[bytes, Truth]:
    count = rng.randint(18, 30)
    everyone = people.make_people(rng, count + 2, "Tamil Nadu")
    listed, mentioned = everyone[:count], everyone[count:]
    notes, notes_pii, notes_lookalikes = _notes(rng, mentioned, count)

    rows, pii = [], []
    for n, (customer, note) in enumerate(zip(listed, notes, strict=True), 1):
        shop = rng.random() < 0.3
        personal = {
            "Customer Name": customer.name,
            "Aadhaar": customer.aadhaar,
            "ref2": customer.pan,
            "Mobile": customer.phone,
            "Email": people.make_email(customer.name),
            "Address": customer.address,
            "Consumer No": people.make_tangedco_consumer(rng),
            "IFSC": people.make_ifsc(rng),
            "GSTIN": people.make_gstin(rng, customer.pan) if shop else None,
        }
        pii += [(COLUMNS[column], value) for column, value in personal.items() if value]
        pii.append(("PINCODE", customer.pincode))
        rows.append(
            {
                "S.No": n,
                **personal,
                "Category": "Commercial" if shop else "Domestic",
                "Connected On": date(2004, 1, 1) + timedelta(days=rng.randint(0, 8000)),
                "Units": rng.randint(40, 1800),
                "Amount Due": rng.choice([0, rng.randint(9000, 1400000) / 100]),
                "Notes": note,
            }
        )
    truth = Truth(
        doc_type="STRUCTURED_DATA",
        fields={"row_count": count, "columns": dict(COLUMNS)},
        pii=list(dict.fromkeys(pii + notes_pii)),
        lookalikes=notes_lookalikes,
    )
    return _write(rows), truth


def _notes(
    rng: random.Random, mentioned: list[people.Person], count: int
) -> tuple[list[str | None], list[tuple[str, str]], list[str]]:
    """One note per row, in a random order, with the personal and lookalike values inside them."""
    brother, tenant = mentioned
    joined = brother.phone.replace(" ", "")
    complaint = f"CMP{people.digits(rng, 6)}"
    notes = [
        f"Hand the bill to brother {brother.name}",
        f"House let out to {tenant.name}, call {tenant.phone} before visiting",
        f"New mobile number {joined} given at the counter",
        f"Complaint {complaint} closed",
        "Meter replaced in June",
        "Asked for a duplicate bill",
        "Paid in cash at the section office",
    ]
    notes += [None] * (count - len(notes))
    rng.shuffle(notes)
    pii = [
        ("PERSON", brother.name),
        ("PERSON", tenant.name),
        ("PHONE", tenant.phone),
        ("PHONE", joined),
    ]
    return notes, pii, [complaint]


def _write(rows: list[dict[str, object]]) -> bytes:
    file = io.BytesIO()
    book = xlsxwriter.Workbook(file, {"in_memory": True})
    # A fixed date, so the same seed always gives the same file.
    book.set_properties({"title": "Made-up customer list", "created": datetime(2026, 1, 1)})
    # A spreadsheet has no page footer, so the tab at the bottom says it is made up.
    sheet = book.add_worksheet("Made-up customers")
    bold = book.add_format({"bold": True, "bg_color": "#E6E6E6", "border": 1})
    formats = {
        "Connected On": book.add_format({"num_format": "dd-mm-yyyy"}),
        "Amount Due": book.add_format({"num_format": "0.00"}),
    }
    for column, (name, width) in enumerate(zip(COLUMNS, _WIDTHS, strict=True)):
        sheet.set_column(column, column, width)
        sheet.write(0, column, name, bold)
        for row, values in enumerate(rows, 1):
            value = values[name]
            if isinstance(value, date):
                sheet.write_datetime(row, column, value, formats[name])
            elif value is not None:
                sheet.write(row, column, value, formats.get(name))
    sheet.freeze_panes(1, 0)
    book.close()
    return file.getvalue()
