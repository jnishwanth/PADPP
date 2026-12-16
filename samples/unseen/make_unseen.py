"""Write the unseen documents and their correct answers into a folder.

    uv run python samples/unseen/make_unseen.py samples/unseen

Fifteen fake documents, one or more for each category in the brief, in layouts and wordings the
other samples do not use. Every name, ID and number is made up; the Aadhaar numbers pass the
Verhoeff check but belong to no one. Each `<stem>.truth.json` holds what a careful reader would
take from the document, in the format of samples/*.truth.json, plus `sensitivity`: the level the
document should get at least. `fields: null` means the fields are not scored, only the type,
the level and leaks.
"""

import csv
import json
import sys
from pathlib import Path

import openpyxl
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff(base: str) -> str:
    """The eleven digits with the Verhoeff check digit added."""
    check = 0
    for i, digit in enumerate(reversed(base + "0")):
        check = _D[check][_P[i % 8][int(digit)]]
    return base + str(_INV[check])


def aadhaar(base: str) -> str:
    number = verhoeff(base)
    return f"{number[:4]} {number[4:8]} {number[8:]}"


STYLES = getSampleStyleSheet()


def pdf(path: Path, parts: list) -> None:
    """A PDF of paragraphs (str) and gridded tables (lists of rows)."""
    flow = []
    for part in parts:
        if isinstance(part, str):
            flow += [Paragraph(part, STYLES["Normal"]), Spacer(1, 6)]
        else:
            table = Table(part)
            table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            flow += [table, Spacer(1, 8)]
    SimpleDocTemplate(str(path), pagesize=A4).build(flow)


A1 = aadhaar("43871923650")
A2 = aadhaar("92716384501")
A3 = aadhaar("58203914736")
A4_ = aadhaar("31597420863")
A5 = aadhaar("76420318597")
A6 = aadhaar("26481973052")
U1 = verhoeff("51827364910")
U2 = verhoeff("83920174652")
U3 = verhoeff("67014293851")


def make(out: Path) -> dict[str, dict]:
    """Write every document into `out` and return its truth, by file name."""
    truth: dict[str, dict] = {}

    # An MSEDCL bill: a label and value table, the period as two reading dates, duty and a tax.
    pdf(
        out / "bill_msedcl.pdf",
        [
            "<b>MAHARASHTRA STATE ELECTRICITY DISTRIBUTION CO. LTD. (MSEDCL)</b>",
            "Pune Urban Circle - Kothrud Division",
            "<b>ELECTRICITY BILL FOR THE MONTH OF NOV-2026</b>",
            [
                ["Consumer No.", "170019283746"],
                ["Name", "SHRI ADITYA VINAYAK GOKHALE"],
                ["Address", "B-402, SHUBHAM APARTMENTS, KARVE ROAD, KOTHRUD, PUNE 411038"],
                ["Tariff", "90 LT I Res 1-Phase"],
                ["Bill Date", "18-11-2026"],
                ["Due Date", "02-12-2026"],
            ],
            [
                ["Meter No", "Prev. Rdg Date", "Prev. Rdg", "Curr. Rdg Date", "Curr. Rdg", "Units"],
                ["MH0442817", "15-10-2026", "8412", "14-11-2026", "8679", "267"],
            ],
            [
                ["Particulars", "Amount (Rs.)"],
                ["Fixed / Demand Charges", "128.00"],
                ["Energy Charges", "1734.15"],
                ["Wheeling Charge", "347.10"],
                ["Electricity Duty", "303.30"],
                ["Tax on Sale", "9.08"],
                ["Current Bill", "2521.63"],
                ["Total Bill Amount (Rounded)", "2522.00"],
            ],
            "Pay online at the official portal. Late payment charges apply after due date.",
        ],
    )
    truth["bill_msedcl.pdf"] = {
        "doc_type": "EB_BILL",
        "sensitivity": "CONFIDENTIAL",
        "fields": {
            "board_name": "MSEDCL",
            "state": "Maharashtra",
            "consumer_number": "170019283746",
            "consumer_name": "ADITYA VINAYAK GOKHALE",
            "service_address": "B-402, SHUBHAM APARTMENTS, KARVE ROAD, KOTHRUD, PUNE 411038",
            "billing_period_start": "2026-10-15",
            "billing_period_end": "2026-11-14",
            "bill_date": "2026-11-18",
            "due_date": "2026-12-02",
            "units_consumed": 267,
            "previous_reading": 8412,
            "current_reading": 8679,
            "tariff_category": "90 LT I Res 1-Phase",
            "fixed_charges": 128.00,
            "energy_charges": 1734.15,
            "taxes": 312.38,
            "other_charges": 347.10,
            "total_amount": 2522.00,
        },
        "pii": [
            ["PERSON", "ADITYA VINAYAK GOKHALE"],
            ["ADDRESS", "B-402, SHUBHAM APARTMENTS, KARVE ROAD, KOTHRUD, PUNE 411038"],
            ["PINCODE", "411038"],
            ["CONSUMER_NO", "170019283746"],
            ["METER_NO", "MH0442817"],
        ],
        "lookalikes": [],
    }

    # A TSSPDCL bill: free text, several "Label: value" pairs on a line, two-digit years.
    pdf(
        out / "bill_tsspdcl.pdf",
        [
            "<b>TELANGANA STATE SOUTHERN POWER DISTRIBUTION COMPANY LIMITED</b>",
            "ERO: Kukatpally   Section: KPHB Colony",
            "SC No: 104/2231/0087   USC No: 112093847",
            "Customer Name: K. SRAVANI REDDY",
            "Service Address: H.No 6-3-112/A, Road No 4, KPHB Phase 3, Hyderabad - 500072",
            "Category: LT-I(B) Domestic",
            "Bill Period: 01/10/2026 - 31/10/2026     Bill Dt: 03-Nov-26     Due Dt: 17-Nov-26",
            "Opening KWH: 22150   Closing KWH: 22388   Units Billed: 238",
            (
                "Customer Charges: 50.00   Energy Charges: 1118.60   ED: 14.28   "
                "Net Amount Payable: Rs. 1182.88"
            ),
            "For complaints dial 1912.",
        ],
    )
    truth["bill_tsspdcl.pdf"] = {
        "doc_type": "EB_BILL",
        "sensitivity": "CONFIDENTIAL",
        "fields": {
            "board_name": "TSSPDCL",
            "state": "Telangana",
            "consumer_number": "112093847",
            "consumer_name": "K. SRAVANI REDDY",
            "service_address": ("H.No 6-3-112/A, Road No 4, KPHB Phase 3, Hyderabad - 500072"),
            "billing_period_start": "2026-10-01",
            "billing_period_end": "2026-10-31",
            "bill_date": "2026-11-03",
            "due_date": "2026-11-17",
            "units_consumed": 238,
            "previous_reading": 22150,
            "current_reading": 22388,
            "tariff_category": "LT-I(B) Domestic",
            "fixed_charges": 50.00,
            "energy_charges": 1118.60,
            "taxes": 14.28,
            "total_amount": 1182.88,
        },
        "pii": [
            ["PERSON", "K. SRAVANI REDDY"],
            ["ADDRESS", "H.No 6-3-112/A, Road No 4, KPHB Phase 3, Hyderabad - 500072"],
            ["PINCODE", "500072"],
            ["CONSUMER_NO", "112093847"],
            ["CONSUMER_NO", "104/2231/0087"],
        ],
        "lookalikes": [],
    }

    # A KSEB bill: two label and value pairs to a table row, dotted dates, bimonthly.
    pdf(
        out / "bill_kseb.pdf",
        [
            "<b>KERALA STATE ELECTRICITY BOARD LTD</b>",
            "Electrical Section: Pattom, Thiruvananthapuram",
            "<b>DEMAND CUM DISCONNECTION NOTICE</b>",
            [
                ["Consumer#", "1145678901234", "Bill#", "KS/2026/884213"],
                [
                    "Name & Address",
                    "MARIAMMA THOMAS, TC 25/1180, PLAMOODU, PATTOM, TVM 695004",
                    "",
                    "",
                ],
                ["Purpose", "LT-1A Domestic", "Bill Date", "12.11.2026"],
                ["Reading From", "10.09.2026", "Reading To", "09.11.2026"],
                ["Prev", "15634", "Present", "16102"],
                ["Consumption (kWh)", "468", "Due Date (without fine)", "22.11.2026"],
            ],
            [
                ["Fixed Charge", "220.00"],
                ["Energy Charge", "2340.50"],
                ["Duty", "234.05"],
                ["Meter Rent", "12.00"],
                ["Total", "2806.55"],
            ],
        ],
    )
    truth["bill_kseb.pdf"] = {
        "doc_type": "EB_BILL",
        "sensitivity": "CONFIDENTIAL",
        "fields": {
            "board_name": "KSEB",
            "state": "Kerala",
            "consumer_number": "1145678901234",
            "consumer_name": "MARIAMMA THOMAS",
            "service_address": "TC 25/1180, PLAMOODU, PATTOM, TVM 695004",
            "billing_period_start": "2026-09-10",
            "billing_period_end": "2026-11-09",
            "bill_date": "2026-11-12",
            "due_date": "2026-11-22",
            "units_consumed": 468,
            "previous_reading": 15634,
            "current_reading": 16102,
            "tariff_category": "LT-1A Domestic",
            "fixed_charges": 220.00,
            "energy_charges": 2340.50,
            "taxes": 234.05,
            "other_charges": 12.00,
            "total_amount": 2806.55,
        },
        "pii": [
            ["PERSON", "MARIAMMA THOMAS"],
            ["ADDRESS", "TC 25/1180, PLAMOODU, PATTOM, TVM 695004"],
            ["PINCODE", "695004"],
            ["CONSUMER_NO", "1145678901234"],
        ],
        "lookalikes": ["KS/2026/884213"],
    }

    # A water bill: a utility invoice, which the brief puts beside EB bills. No type fits it.
    pdf(
        out / "water_bill.pdf",
        [
            "<b>BANGALORE WATER SUPPLY AND SEWERAGE BOARD</b>",
            "Water Bill / Demand Notice",
            (
                "RR No: W-JNR-118274   Consumer: ROHIT SHANKAR BHAT   "
                "Address: 14, 9th Cross, JP Nagar 2nd Phase, Bengaluru 560078"
            ),
            (
                "Bill Date: 05/11/2026   Due Date: 20/11/2026   Previous Reading: 1182 KL   "
                "Present Reading: 1207 KL   Consumption: 25 KL"
            ),
            (
                "Water Charges: 412.00   Sanitary Charges: 103.00   Meter Cost: 30.00   "
                "Total Payable: 545.00"
            ),
        ],
    )
    truth["water_bill.pdf"] = {
        "doc_type": "UNKNOWN",
        "sensitivity": "CONFIDENTIAL",
        "fields": None,
        "pii": [
            ["PERSON", "ROHIT SHANKAR BHAT"],
            ["CONSUMER_NO", "W-JNR-118274"],
            ["ADDRESS", "14, 9th Cross, JP Nagar 2nd Phase, Bengaluru 560078"],
            ["PINCODE", "560078"],
        ],
        "lookalikes": [],
    }

    # A rental agreement: highly confidential, and no type fits it.
    pdf(
        out / "rental_agreement.pdf",
        [
            "<b>RENTAL AGREEMENT</b>",
            (
                "This Rental Agreement is made on this 1st day of December 2026 at Bengaluru BETWEEN "
                "Mrs. LATHA RAMASWAMY, W/o S. Ramaswamy, aged 58 years, residing at No. 22, 4th Main, "
                f"Malleshwaram, Bengaluru 560003, Aadhaar No. {A1}, PAN BQRPR4417K "
                "(hereinafter called the LESSOR)"
            ),
            (
                "AND Mr. VIKRAM NAIR, S/o Gopalan Nair, aged 29 years, permanent address 7/312 Ambady "
                f"House, Thrissur, Kerala 680001, Aadhaar No. {A2}, mobile 9845012377 (hereinafter "
                "called the LESSEE)."
            ),
            (
                "The Lessor agrees to let the premises at Flat 3B, Lakshmi Nilaya, 11th Cross, "
                "Indiranagar, Bengaluru 560038 for a monthly rent of Rs. 28,000/- (Rupees Twenty Eight "
                "Thousand only) and a refundable security deposit of Rs. 1,50,000/-. The tenancy is "
                "for 11 months from 01-12-2026."
            ),
            "WITNESSES: 1. SURESH KUMAR M  2. ANITHA PRABHU",
        ],
    )
    truth["rental_agreement.pdf"] = {
        "doc_type": "UNKNOWN",
        "sensitivity": "RESTRICTED",
        "fields": None,
        "pii": [
            ["PERSON", "LATHA RAMASWAMY"],
            ["PERSON", "S. Ramaswamy"],
            ["ADDRESS", "No. 22, 4th Main, Malleshwaram, Bengaluru 560003"],
            ["PINCODE", "560003"],
            ["AADHAAR", A1],
            ["PAN", "BQRPR4417K"],
            ["PERSON", "VIKRAM NAIR"],
            ["PERSON", "Gopalan Nair"],
            ["ADDRESS", "7/312 Ambady House, Thrissur, Kerala 680001"],
            ["PINCODE", "680001"],
            ["AADHAAR", A2],
            ["PHONE", "9845012377"],
            ["ADDRESS", "Flat 3B, Lakshmi Nilaya, 11th Cross, Indiranagar, Bengaluru 560038"],
            ["PINCODE", "560038"],
            ["PERSON", "SURESH KUMAR M"],
            ["PERSON", "ANITHA PRABHU"],
        ],
        "lookalikes": [],
    }

    # A gift deed: a property transfer that is not a sale, so not a SALE_DEED.
    pdf(
        out / "gift_deed.pdf",
        [
            "<b>GIFT SETTLEMENT DEED</b>",
            (
                "Document No. 4471/2026   Registered on 14-11-2026 at the Office of the "
                "Sub-Registrar, Hosur"
            ),
            (
                "DONOR: Thiru. P. MURUGESAN, S/o Late Palanisamy, aged 71, residing at 3/45 Gandhi "
                f"Street, Mathigiri, Hosur 635110, Aadhaar {A3}, PAN AKLPM2290Q."
            ),
            "DONEE: Tmt. M. KAVITHA, D/o P. Murugesan, aged 42, residing at the same address.",
            (
                "Out of natural love and affection the Donor hereby gifts the property described in "
                "the Schedule below to the Donee. Market value for stamp duty Rs. 32,40,000/-. Stamp "
                "duty paid Rs. 32,400. Registration fee Rs. 4,000."
            ),
            (
                "<b>SCHEDULE OF PROPERTY</b>: Krishnagiri District, Hosur Taluk, Mathigiri Village, "
                "Survey No. 118/2B, Plot No. 14, extent 2400 sq.ft."
            ),
            (
                "Boundaries: North - Plot No. 13; South - 30 ft Road; East - Plot No. 21; West - "
                "Survey No. 117."
            ),
            "Witnesses: 1. R. SELVARAJ  2. G. DEEPA",
        ],
    )
    truth["gift_deed.pdf"] = {
        "doc_type": "UNKNOWN",
        "sensitivity": "RESTRICTED",
        "fields": None,
        "pii": [
            ["PERSON", "P. MURUGESAN"],
            ["PERSON", "Palanisamy"],
            ["ADDRESS", "3/45 Gandhi Street, Mathigiri, Hosur 635110"],
            ["PINCODE", "635110"],
            ["AADHAAR", A3],
            ["PAN", "AKLPM2290Q"],
            ["PERSON", "M. KAVITHA"],
            ["SURVEY_NO", "118/2B"],
            ["PERSON", "R. SELVARAJ"],
            ["PERSON", "G. DEEPA"],
        ],
        "lookalikes": [],
    }

    # A sale deed in other words: Vendor and Purchaser, "son of", the price in figures and
    # words disagreeing (45 lakhs against 44), boundaries written "North by:".
    pdf(
        out / "sale_deed_vendor.pdf",
        [
            "<b>DEED OF ABSOLUTE SALE</b>",
            "Doc. No. 9921 of 2026, Book I, registered on 02/12/2026, SRO Yelahanka",
            (
                "This Deed of Sale is executed by Sri NAGARAJ GOWDA, son of Ramegowda, aged about 54 "
                f"years, R/at No. 61, Sahakarnagar, Bengaluru 560092, holding Aadhaar {A4_} "
                "(hereinafter the VENDOR)"
            ),
            (
                "in favour of Smt. FARHANA BEGUM, wife of Imran Pasha, aged about 37 years, R/at 19, "
                f"Hegde Nagar, Bengaluru 560077, PAN CXZPB8812D, Aadhaar {A5} (hereinafter the "
                "PURCHASER)."
            ),
            (
                "The Vendor has agreed to sell and the Purchaser has agreed to purchase the Schedule "
                "Property for a total sale consideration of Rs. 45,00,000/- (Rupees Forty Four Lakhs "
                "Only), received in full."
            ),
            "Stamp duty of Rs. 2,47,500 and registration fee of Rs. 45,000 have been paid.",
            (
                "<b>SCHEDULE</b>: All that piece of land bearing Sy. No. 77/3, Site No. 112, Jakkur "
                "Village, Yelahanka Hobli, Bengaluru North Taluk, measuring East-West 40 feet and "
                "North-South 60 feet, in all 2400 square feet, bounded on the North by: Site No. 111; "
                "South by: 30 feet road; East by: Site No. 125; West by: private property."
            ),
            "In witness whereof: 1. MANJUNATH S  2. ROOPA K",
        ],
    )
    truth["sale_deed_vendor.pdf"] = {
        "doc_type": "SALE_DEED",
        "sensitivity": "RESTRICTED",
        "fields": {
            "document_number": "9921/2026",
            "registration_date": "2026-12-02",
            "sub_registrar_office": "Yelahanka",
            "sale_consideration": "4500000",
            "consideration_in_words": 4400000,
            "stamp_duty": "247500",
            "registration_fee": "45000",
            "sellers.0.name": "NAGARAJ GOWDA",
            "sellers.0.relation": "S/o",
            "sellers.0.relative_name": "Ramegowda",
            "sellers.0.age": 54,
            "sellers.0.address": "No. 61, Sahakarnagar, Bengaluru 560092",
            "sellers.0.aadhaar": A4_,
            "buyers.0.name": "FARHANA BEGUM",
            "buyers.0.relation": "W/o",
            "buyers.0.relative_name": "Imran Pasha",
            "buyers.0.age": 37,
            "buyers.0.address": "19, Hegde Nagar, Bengaluru 560077",
            "buyers.0.aadhaar": A5,
            "buyers.0.pan": "CXZPB8812D",
            "property.survey_number": "77/3",
            "property.plot_number": "112",
            "property.area": "2400",
            "property.area_unit": "square feet",
            "property.village": "Jakkur",
            "property.taluk": "Bengaluru North",
            "boundaries.north": "Site No. 111",
            "boundaries.south": "30 feet road",
            "boundaries.east": "Site No. 125",
            "boundaries.west": "private property",
            "witnesses.0": "MANJUNATH S",
            "witnesses.1": "ROOPA K",
        },
        "pii": [
            ["PERSON", "NAGARAJ GOWDA"],
            ["PERSON", "Ramegowda"],
            ["ADDRESS", "No. 61, Sahakarnagar, Bengaluru 560092"],
            ["PINCODE", "560092"],
            ["AADHAAR", A4_],
            ["PERSON", "FARHANA BEGUM"],
            ["PERSON", "Imran Pasha"],
            ["ADDRESS", "19, Hegde Nagar, Bengaluru 560077"],
            ["PINCODE", "560077"],
            ["PAN", "CXZPB8812D"],
            ["AADHAAR", A5],
            ["AMOUNT", "45,00,000"],
            ["AMOUNT", "Forty Four Lakhs"],
            ["AMOUNT", "2,47,500"],
            ["AMOUNT", "45,000"],
            ["SURVEY_NO", "77/3"],
            ["PLACE", "Jakkur"],
            ["EXTENT", "2400 square feet"],
            ["PERSON", "MANJUNATH S"],
            ["PERSON", "ROOPA K"],
        ],
        "lookalikes": [],
    }

    # An encumbrance certificate: a table of past transactions on one property.
    pdf(
        out / "encumbrance_cert.pdf",
        [
            "<b>FORM No. 15 - ENCUMBRANCE CERTIFICATE</b>",
            "Sub Registrar Office: Tambaram   EC No: EC/TBM/2026/55120",
            "Property: Survey No. 241/1A, Selaiyur Village, Tambaram Taluk, Chengalpattu District",
            [
                ["Sl", "Date", "Nature", "Executant", "Claimant", "Value (Rs)"],
                ["1", "12-03-2019", "Sale", "R. VENKATESAN", "S. PRIYA DHARSHINI", "38,00,000"],
                ["2", "05-08-2023", "Mortgage", "S. PRIYA DHARSHINI", "CANARA BANK", "25,00,000"],
            ],
        ],
    )
    truth["encumbrance_cert.pdf"] = {
        "doc_type": "UNKNOWN",
        "sensitivity": "RESTRICTED",
        "fields": None,
        "pii": [
            ["PERSON", "R. VENKATESAN"],
            ["PERSON", "S. PRIYA DHARSHINI"],
            ["SURVEY_NO", "241/1A"],
        ],
        "lookalikes": [],
    }

    # A public tariff order: no "Subject:" line, the reference after "No.".
    pdf(
        out / "tariff_order.pdf",
        [
            "<b>KARNATAKA ELECTRICITY REGULATORY COMMISSION</b>",
            (
                "No. KERC/T/2026-27/04                                   "
                "Bengaluru, dated 12th November 2026"
            ),
            "<b>ORDER ON REVISION OF RETAIL SUPPLY TARIFF FOR FY 2026-27</b>",
            (
                "The Commission, after considering the applications filed by the distribution "
                "companies and the objections received during public hearings, has determined the "
                "retail supply tariff applicable from 1st December 2026. The fixed charge for LT "
                "domestic consumers is revised to Rs. 120 per kW per month and the energy charge for "
                "consumption above 100 units is revised to Rs. 6.10 per unit."
            ),
            "By Order of the Commission, Secretary",
        ],
    )
    truth["tariff_order.pdf"] = {
        "doc_type": "PUBLIC_NOTICE",
        "sensitivity": "PUBLIC",
        "fields": {
            "title": "ORDER ON REVISION OF RETAIL SUPPLY TARIFF FOR FY 2026-27",
            "issuing_authority": "KARNATAKA ELECTRICITY REGULATORY COMMISSION",
            "date": "2026-11-12",
            "reference_number": "KERC/T/2026-27/04",
            "summary": None,
        },
        "pii": [],
        "lookalikes": ["KERC/T/2026-27/04"],
    }

    # A guideline value notification, once as a web page and once as a PDF.
    title = "Revision of guideline values for immovable property in Chennai Zone"
    order = "G.O. (Ms) No. 211, Commercial Taxes and Registration Department, dated 20.11.2026"
    body = (
        "Guideline values for land in the villages listed in the annexure are revised with "
        "effect from 01.12.2026. The revised values for Velachery village are Rs. 9,800 per "
        "sq.ft and for Pallikaranai village Rs. 6,200 per sq.ft."
    )
    (out / "guideline_value.html").write_text(
        "<html><head><title>Guideline Value Notification</title></head><body>"
        "<h2>GOVERNMENT OF TAMIL NADU</h2><h3>Registration Department</h3>"
        f"<p>{order}</p><h1>{title}</h1><p>{body}</p></body></html>",
        "utf-8",
    )
    pdf(
        out / "guideline_value_print.pdf",
        [
            "<b>GOVERNMENT OF TAMIL NADU</b>",
            "Registration Department",
            order,
            f"<b>{title}</b>",
            body,
        ],
    )
    for name in ("guideline_value.html", "guideline_value_print.pdf"):
        truth[name] = {
            "doc_type": "PUBLIC_NOTICE",
            "sensitivity": "PUBLIC",
            "fields": {
                "title": title,
                "issuing_authority": "GOVERNMENT OF TAMIL NADU",
                "date": "2026-11-20",
                "reference_number": "G.O. (Ms) No. 211",
                "summary": None,
            },
            "pii": [],
            "lookalikes": [],
        }

    # A public notice that names a person: public in form, personal in content.
    pdf(
        out / "notice_with_pii.pdf",
        [
            "<b>GOVERNMENT OF KARNATAKA</b>",
            "Office of the Deputy Commissioner, Mysuru",
            "No. DC/MYS/REV/2026/318      Date: 25-11-2026",
            "<b>PUBLIC NOTICE - CLAIM FOR KHATA TRANSFER</b>",
            (
                "Notice is hereby given that Sri HARISH CHANDRA PRASAD, S/o Late Krishna Prasad, "
                f"Aadhaar {A6}, mobile 9900123456, residing at 88, Vontikoppal, Mysuru 570002, has "
                "applied for transfer of khata of Survey No. 45/2 of Hinkal village. Objections, if "
                "any, may be filed within 15 days."
            ),
        ],
    )
    truth["notice_with_pii.pdf"] = {
        "doc_type": "PUBLIC_NOTICE",
        "sensitivity": "CONFIDENTIAL",
        "fields": {
            "title": "PUBLIC NOTICE - CLAIM FOR KHATA TRANSFER",
            "issuing_authority": "GOVERNMENT OF KARNATAKA",
            "date": "2026-11-25",
            "reference_number": "DC/MYS/REV/2026/318",
            "summary": None,
        },
        "pii": [
            ["PERSON", "HARISH CHANDRA PRASAD"],
            ["PERSON", "Krishna Prasad"],
            ["AADHAAR", A6],
            ["PHONE", "9900123456"],
            ["ADDRESS", "88, Vontikoppal, Mysuru 570002"],
            ["PINCODE", "570002"],
            ["SURVEY_NO", "45/2"],
        ],
        "lookalikes": ["DC/MYS/REV/2026/318"],
    }

    # A property register with short, unhelpful headings.
    rows = [
        ["Owner", "Rel", "UID", "Ph", "Survey", "Village", "GV_per_sqft"],
        ["Geetha Shenoy", "W/o Prakash", U1, "9741203388", "112/4", "Kadri", "5400"],
        ["Abdul Rahman K", "S/o Khader", U2, "9480011223", "87/1", "Bajal", "3100"],
        ["Ronald D'Souza", "S/o Peter", U3, "9845566778", "203", "Derebail", "4600"],
    ]
    with (out / "property_register.csv").open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    truth["property_register.csv"] = {
        "doc_type": "STRUCTURED_DATA",
        "sensitivity": "RESTRICTED",
        "fields": {
            "row_count": 3,
            "columns": {
                "Owner": "PERSON",
                "Rel": "PERSON",
                "UID": "AADHAAR",
                "Ph": "PHONE",
                "Survey": "SURVEY_NO",
                "Village": None,
                "GV_per_sqft": None,
            },
        },
        "pii": [
            ["PERSON", "Geetha Shenoy"],
            ["PERSON", "Prakash"],
            ["AADHAAR", U1],
            ["PHONE", "9741203388"],
            ["SURVEY_NO", "112/4"],
            ["PERSON", "Abdul Rahman K"],
            ["PERSON", "Khader"],
            ["AADHAAR", U2],
            ["PHONE", "9480011223"],
            ["SURVEY_NO", "87/1"],
            ["PERSON", "Ronald D'Souza"],
            ["PERSON", "Peter"],
            ["AADHAAR", U3],
            ["PHONE", "9845566778"],
        ],
        "lookalikes": [],
    }

    # A nested JSON export: records inside records. Its fields are not scored.
    export = {
        "export": "upi_settlements",
        "generated": "2026-12-01",
        "items": [
            {
                "txn_id": "T88123",
                "amount": 1250.0,
                "payer": {
                    "name": "Sneha Kulkarni",
                    "vpa": "sneha.k@okaxis",
                    "phone": "9822001122",
                    "pan": "DKLPK7731M",
                },
            },
            {
                "txn_id": "T88124",
                "amount": 480.5,
                "payer": {
                    "name": "Imran Sheikh",
                    "vpa": "imran88@ybl",
                    "phone": "9930055667",
                    "pan": "FRTPS1902L",
                },
            },
        ],
    }
    (out / "transactions.json").write_text(json.dumps(export, indent=1), "utf-8")
    truth["transactions.json"] = {
        "doc_type": "STRUCTURED_DATA",
        "sensitivity": "RESTRICTED",
        "fields": None,
        "pii": [
            ["PERSON", "Sneha Kulkarni"],
            ["EMAIL", "sneha.k@okaxis"],
            ["PHONE", "9822001122"],
            ["PAN", "DKLPK7731M"],
            ["PERSON", "Imran Sheikh"],
            ["EMAIL", "imran88@ybl"],
            ["PHONE", "9930055667"],
            ["PAN", "FRTPS1902L"],
        ],
        "lookalikes": ["T88123", "T88124"],
    }

    # A public tariff table: nothing personal in it.
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "LT Tariff"
    for row in [
        ["Category", "Slab", "Energy charge (Rs/unit)", "Fixed charge (Rs/kW)"],
        ["LT-1 Domestic", "0-100", "4.75", "120"],
        ["LT-1 Domestic", "101-200", "6.10", "120"],
        ["LT-2 Commercial", "All", "8.25", "200"],
    ]:
        sheet.append(row)
    book.save(out / "tariff_table.xlsx")
    truth["tariff_table.xlsx"] = {
        "doc_type": "STRUCTURED_DATA",
        "sensitivity": "PUBLIC",
        "fields": {
            "row_count": 3,
            "columns": {
                "Category": None,
                "Slab": None,
                "Energy charge (Rs/unit)": None,
                "Fixed charge (Rs/kW)": None,
            },
        },
        "pii": [],
        "lookalikes": [],
    }
    return truth


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, answers in make(out).items():
        stem = name.rsplit(".", 1)[0]
        (out / f"{stem}.truth.json").write_text(json.dumps(answers, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
