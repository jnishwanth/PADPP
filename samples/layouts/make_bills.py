"""Generate 10 synthetic one-page Indian electricity bills (PDF) plus truth files.

Every value is invented, following the fake-value rules: consumer numbers start with 00,
meter numbers start with ZZ, phones use the 90000 000xx pattern, emails end in example.com,
GSTINs are built around a PAN whose fourth letter is D, IFSC bank code ZZZZ.
"""

import json
import os
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

# The footer and fine print are grey.
GREY = HexColor("#666666")

HERE = os.path.dirname(os.path.abspath(__file__))
SUP = "/System/Library/Fonts/Supplemental/"
for name, f in [
    ("Arial", "Arial.ttf"),
    ("Arial-B", "Arial Bold.ttf"),
    ("Verdana", "Verdana.ttf"),
    ("Verdana-B", "Verdana Bold.ttf"),
    ("Georgia", "Georgia.ttf"),
    ("Georgia-B", "Georgia Bold.ttf"),
    ("Tahoma", "Tahoma.ttf"),
    ("Tahoma-B", "Tahoma Bold.ttf"),
    ("Courier", "Courier New.ttf"),
    ("Courier-B", "Courier New Bold.ttf"),
    ("Times", "Times New Roman.ttf"),
    ("Times-B", "Times New Roman Bold.ttf"),
    ("Narrow", "Arial Narrow.ttf"),
    ("Narrow-B", "Arial Narrow Bold.ttf"),
    ("Trebuchet", "Trebuchet MS.ttf"),
    ("Trebuchet-B", "Trebuchet MS Bold.ttf"),
]:
    pdfmetrics.registerFont(TTFont(name, SUP + f))

W, H = A4
RUPEE = "₹"
D = lambda x: Decimal(str(x))
q2 = lambda x: Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


# ---------------------------------------------------------------- formatting
def indian(v, dec=2):
    v = Decimal(v)
    s = f"{abs(v):.{dec}f}"
    ip, _, fp = s.partition(".")
    if len(ip) > 3:
        head, tail = ip[:-3], ip[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        ip = ",".join(parts) + "," + tail
    return ip + ("." + fp if dec else "")


def money(v, style):
    """style = (symbol, commas, decimals).  symbol in '', 'Rs.', 'Rs', 'Rs. ', '₹', '₹ '."""
    sym, commas, dec = style
    s = indian(v, dec) if commas else f"{Decimal(v):.{dec}f}"
    return f"{sym}{s}"


MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def dstr(d, style):
    if style == "dd-mm-yyyy":
        return f"{d.day:02d}-{d.month:02d}-{d.year}"
    if style == "dd/mm/yyyy":
        return f"{d.day:02d}/{d.month:02d}/{d.year}"
    if style == "dd.mm.yyyy":
        return f"{d.day:02d}.{d.month:02d}.{d.year}"
    if style == "dd Mon yyyy":
        return f"{d.day:02d} {MON[d.month - 1]} {d.year}"
    if style == "dd-Mon-yyyy":
        return f"{d.day:02d}-{MON[d.month - 1]}-{d.year}"
    if style == "dd-Mon-yy":
        return f"{d.day:02d}-{MON[d.month - 1]}-{d.year % 100:02d}"
    if style == "d Month yyyy":
        return f"{d.day} {MONTH[d.month - 1]} {d.year}"
    raise ValueError(style)


# ---------------------------------------------------------------- calculation
def calc(units, fixed, slabs, others, tax_rate=None, tax=None):
    energy = D(0)
    rows = []
    for lo, hi, rate in slabs:
        n = max(0, min(units, hi) - lo)
        if n:
            amt = q2(D(n) * D(rate))
            rows.append(
                {"frm": lo + 1, "to": min(units, hi), "units": n, "rate": D(rate), "amt": amt}
            )
            energy += amt
    fixed = q2(fixed)
    oth = [(lab, q2(energy * D("0.07") if a is None else a)) for lab, a in others]
    if tax is None:
        tax = q2((fixed + energy + sum(a for _, a in oth)) * D(tax_rate))
    tax = q2(tax)
    total = fixed + energy + sum(a for _, a in oth) + tax
    return {
        "fixed": fixed,
        "energy": energy,
        "slabs": rows,
        "others": oth,
        "tax": tax,
        "total": total,
    }


# ---------------------------------------------------------------- drawing helper
class Page:
    def __init__(self, path):
        self.c = canvas.Canvas(path, pagesize=A4)
        self.c.setTitle("Synthetic sample electricity bill")
        self.c.setAuthor("Synthetic test data generator")

    def _w(self, s, font, size):
        total = 0
        for seg, f in self._split(s, font):
            total += pdfmetrics.stringWidth(seg, f, size)
        return total

    @staticmethod
    def _split(s, font):
        out, cur = [], ""
        for ch in s:
            if ch == RUPEE:
                if cur:
                    out.append((cur, font))
                    cur = ""
                out.append((ch, "Georgia-B" if font.endswith("-B") else "Georgia"))
            else:
                cur += ch
        if cur:
            out.append((cur, font))
        return out

    def t(self, x, top, s, font="Arial", size=9, color=black, a="l"):
        c = self.c
        c.setFillColor(color)
        w = self._w(s, font, size)
        if a == "r":
            x -= w
        elif a == "c":
            x -= w / 2
        y = H - top
        for seg, f in self._split(s, font):
            c.setFont(f, size)
            c.drawString(x, y, seg)
            x += pdfmetrics.stringWidth(seg, f, size)
        return w

    def line(self, x1, t1, x2, t2, w=0.6, color=black, dash=None):
        c = self.c
        c.setStrokeColor(color)
        c.setLineWidth(w)
        c.setDash(*(dash or ([], 0)))
        c.line(x1, H - t1, x2, H - t2)
        c.setDash([], 0)

    def box(self, x, top, w, h, stroke=black, fill=None, lw=0.6):
        c = self.c
        c.setLineWidth(lw)
        if fill is not None:
            c.setFillColor(fill)
        if stroke is not None:
            c.setStrokeColor(stroke)
        c.rect(
            x,
            H - top - h,
            w,
            h,
            stroke=1 if stroke is not None else 0,
            fill=1 if fill is not None else 0,
        )

    def footer(self, color=GREY):
        self.t(W / 2, H - 22, "SYNTHETIC SAMPLE - NOT A REAL BILL", "Arial", 7, color, "c")

    def save(self):
        self.footer()
        self.c.showPage()
        self.c.save()


def build(s):
    """Fill derived fields on a spec."""
    s["calc"] = calc(
        s["units"], s["fixed"], s["slabs"], s["others"], s.get("tax_rate"), s.get("tax")
    )
    s["curr"] = s["prev"] + s["units"]
    return s


def M(s, v):
    return money(v, s["mstyle"])


def DT(s, d):
    return dstr(d, s["dstyle"])


# =========================================================== 01 MSEDCL (Maharashtra)
def draw01(s, p):
    cl = s["calc"]
    L = s["L"]
    navy, light = HexColor("#0b3d6e"), HexColor("#e8eef5")
    p.box(0, 0, W, 78, None, navy)
    p.t(30, 34, "Maharashtra State Electricity Distribution Co. Ltd.", "Arial-B", 15, white)
    p.t(30, 50, "(MSEDCL)  -  Government of Maharashtra Undertaking", "Arial", 9, white)
    p.t(30, 65, "Regd. Office: " + s["board_addr"] + "   GSTIN: " + s["gstin"], "Arial", 7.5, white)
    p.t(W - 30, 34, "TAX INVOICE - ELECTRICITY BILL", "Arial-B", 10, white, "r")
    p.t(W - 30, 50, "Bill No. " + s["bill_no"], "Arial", 8, white, "r")
    # boxed header grid, 4 columns x 2 rows, label in small type above value
    cells = [
        (L["consumer_number"], s["consumer_no"]),
        ("Billing Unit", s["bu"]),
        (L["bill_date"], DT(s, s["bill_date"])),
        (L["due_date"], DT(s, s["due"])),
        (L["ps"], DT(s, s["ps"])),
        (L["pe"], DT(s, s["pe"])),
        (L["units"], str(s["units"])),
        (L["tariff"], s["tariff"]),
    ]
    x0, y0, cw, ch = 30, 92, (W - 60) / 4, 40
    for i, (lab, val) in enumerate(cells):
        r, cidx = divmod(i, 4)
        x, y = x0 + cidx * cw, y0 + r * ch
        p.box(x, y, cw, ch, black, light if r == 0 else None, 0.7)
        p.t(x + 5, y + 12, lab, "Arial", 7, HexColor("#444444"))
        size = 9.5 if len(val) < 16 else 8
        p.t(x + 5, y + 30, val, "Arial-B", size)
    # consumer block
    y = 192
    p.t(30, y, L["consumer_name"] + ":", "Arial", 8.5)
    p.t(135, y, s["name"], "Arial-B", 10)
    p.t(30, y + 17, L["service_address"] + ":", "Arial", 8.5)
    for i, ln in enumerate(s["addr"]):
        p.t(135, y + 17 + i * 12.5, ln, "Arial", 9.5)
    p.t(W - 30, y, "Sub-Division: " + s["subdiv"], "Arial", 8.5, a="r")
    p.t(W - 30, y + 14, "Customer Care: " + s["helpline"], "Arial", 8.5, a="r")
    # reading table
    y = 285
    p.t(30, y - 6, "Meter Reading Details", "Arial-B", 9.5, navy)
    cols = [30, 150, 260, 370, 450, W - 30]
    heads = ["Meter No.", L["prev"], L["curr"], "Multiplier", L["units"]]
    p.box(30, y, W - 60, 18, black, navy)
    for i, h in enumerate(heads):
        p.t(cols[i] + 6, y + 12.5, h, "Arial-B", 8, white)
    p.box(30, y + 18, W - 60, 20, black)
    vals = [s["meter"], str(s["prev"]), str(s["curr"]), "1", str(s["units"])]
    for i, v in enumerate(vals):
        p.t(cols[i] + 6, y + 32, v, "Arial", 9.5)
    for cx in cols[1:5]:
        p.line(cx, y, cx, y + 38, 0.5)
    # charges table
    y = 355
    p.t(30, y - 6, "Details of Current Month Charges", "Arial-B", 9.5, navy)
    p.box(30, y, W - 60, 18, black, navy)
    p.t(36, y + 12.5, "Description", "Arial-B", 8.5, white)
    p.t(W - 36, y + 12.5, "Amount (Rs.)", "Arial-B", 8.5, white, "r")
    rows = [(L["fixed"], cl["fixed"])]
    for r in cl["slabs"]:
        rows.append(
            (f"   {L['energy']} - slab {r['frm']} to {r['to']} units @ {r['rate']}/unit", r["amt"])
        )
    rows.append((f"{L['energy']} (total)", cl["energy"]))
    rows.extend(cl["others"])
    rows.append((L["taxes"], cl["tax"]))
    rowh = 17
    for i, (lab, amt) in enumerate(rows):
        yy = y + 18 + i * rowh
        p.box(30, yy, W - 60, rowh, black, light if i % 2 else None, 0.4)
        # slab detail rows have an amount in the same column, so 'Energy Charges (total)' is last
        p.t(36, yy + 12, lab, "Arial", 9)
        p.t(W - 36, yy + 12, M(s, amt), "Arial", 9, a="r")
    yy = y + 18 + len(rows) * rowh
    p.box(30, yy, W - 60, 24, black, HexColor("#fff3c4"), 0.9)
    p.t(36, yy + 16, L["total"], "Arial-B", 11)
    p.t(W - 36, yy + 16, M(s, cl["total"]), "Arial-B", 11.5, a="r")
    yy += 38
    p.t(
        30,
        yy,
        "Pay online at the board's portal or at any authorised collection centre. Cheques payable to the company.",
        "Arial",
        7.5,
        HexColor("#444444"),
    )
    p.t(
        30,
        yy + 12,
        "Bank: Example Bank   A/c "
        + s["bank_ac"]
        + "   IFSC "
        + s["ifsc"]
        + "  (collection account of the board)",
        "Arial",
        7.5,
        HexColor("#444444"),
    )
    p.t(
        30,
        yy + 24,
        "Note: the slab rows above are shown for information; the amount of energy charges is the line marked (total).",
        "Arial",
        7,
        HexColor("#666666"),
    )


# =========================================================== 02 TSSPDCL (Telangana)
def draw02(s, p):
    cl, L = s["calc"], s["L"]
    teal = HexColor("#00695c")
    p.t(30, 40, "TSSPDCL", "Arial-B", 22, teal)
    p.t(165, 30, "Southern Power Distribution Company of Telangana Limited", "Arial-B", 11)
    p.t(165, 44, "Telangana  |  " + s["board_addr"], "Arial", 8)
    p.t(165, 56, "Helpline " + s["helpline"] + "   |   " + s["board_email"], "Arial", 8)
    p.line(30, 68, W - 30, 68, 2, teal)
    p.t(30, 86, "ELECTRICITY BILL - " + s["bill_title"], "Arial-B", 10, teal)

    # label above value, three columns, no boxes
    def lv(x, y, lab, val, bold=True, wlim=None):
        p.t(x, y, lab, "Arial", 7, HexColor("#555555"))
        p.t(x, y + 12, val, "Arial-B" if bold else "Arial", 10)

    lv(30, 108, L["consumer_number"], s["consumer_no"])
    lv(210, 108, "ERO / Section", s["ero"], True)
    lv(400, 108, L["bill_date"], DT(s, s["bill_date"]))
    lv(30, 142, L["consumer_name"], s["name"])
    lv(400, 142, L["due_date"], DT(s, s["due"]))
    p.t(30, 176, L["service_address"], "Arial", 7, HexColor("#555555"))
    for i, ln in enumerate(s["addr"]):
        p.t(30, 188 + i * 12, ln, "Arial", 10)
    lv(400, 176, L["tariff"], s["tariff"], True)
    p.line(30, 222, W - 30, 222, 0.5, HexColor("#999999"))
    lv(30, 236, L["ps"], DT(s, s["ps"]))
    lv(210, 236, L["pe"], DT(s, s["pe"]))
    lv(400, 236, "Meter Number", s["meter"])
    # readings small table
    y = 280
    p.t(30, y - 6, "Meter Readings", "Arial-B", 9, teal)
    xs = [30, 150, 270, 390, W - 30]
    p.box(30, y, W - 60, 18, teal, HexColor("#e0f2f1"))
    for i, h in enumerate([L["prev"], L["curr"], "Multiplying Factor", L["units"]]):
        p.t(xs[i] + 6, y + 12.5, h, "Arial-B", 8)
    p.box(30, y + 18, W - 60, 20, teal)
    for i, v in enumerate([str(s["prev"]), str(s["curr"]), "1", str(s["units"])]):
        p.t(xs[i] + 6, y + 32, v, "Arial", 10)
    for cx in xs[1:4]:
        p.line(cx, y, cx, y + 38, 0.5, teal)
    # charges
    y = 350
    p.t(30, y - 6, "Charges for the month", "Arial-B", 9, teal)
    rows = [(L["fixed"], cl["fixed"])]
    rows.append((L["energy"], cl["energy"]))
    rows.extend(cl["others"])
    rows.append((L["taxes"], cl["tax"]))
    p.box(30, y, W - 60, 18, teal, HexColor("#e0f2f1"))
    p.t(36, y + 12.5, "Particulars", "Arial-B", 8)
    p.t(W - 36, y + 12.5, "Rs.", "Arial-B", 8, a="r")
    for i, (lab, amt) in enumerate(rows):
        yy = y + 18 + i * 18
        p.line(30, yy + 18, W - 30, yy + 18, 0.3, HexColor("#aaaaaa"))
        p.t(36, yy + 12.5, lab, "Arial", 9.5)
        p.t(W - 36, yy + 12.5, M(s, amt), "Arial", 9.5, a="r")
    yy = y + 18 + len(rows) * 18 + 6
    p.line(30, yy, W - 30, yy, 1.5, teal)
    p.t(36, yy + 20, L["total"], "Arial-B", 12)
    p.t(W - 36, yy + 20, M(s, cl["total"]), "Arial-B", 13, a="r")
    p.t(30, yy + 52, "Slab detail for energy charges:", "Arial", 7.5, HexColor("#555555"))
    for i, r in enumerate(cl["slabs"]):
        p.t(
            30,
            yy + 63 + i * 10,
            f"  {r['frm']}-{r['to']} units: {r['units']} x {r['rate']} = {M(s, r['amt'])}",
            "Arial",
            7.5,
            HexColor("#555555"),
        )
    p.t(
        30,
        yy + 63 + len(cl["slabs"]) * 10 + 14,
        "GSTIN of the company: "
        + s["gstin"]
        + "    Pay at Meeseva / TS online / any e-seva counter.",
        "Arial",
        7.5,
        HexColor("#555555"),
    )


# =========================================================== 03 KSEB (Kerala)
def draw03(s, p):
    cl, L = s["calc"], s["L"]
    g = HexColor("#1b5e20")
    p.box(0, 0, W, 60, None, HexColor("#fff8e1"))
    p.t(W / 2, 28, "KERALA STATE ELECTRICITY BOARD LIMITED  (KSEB)", "Georgia-B", 14, g, "c")
    p.t(W / 2, 43, s["board_addr"] + "   |   CIN/GSTIN: " + s["gstin"], "Georgia", 7.5, black, "c")
    p.t(
        W / 2,
        54,
        "Bi-monthly electricity bill  -  Helpline " + s["helpline"],
        "Georgia",
        7.5,
        black,
        "c",
    )
    p.line(30, 62, W - 30, 62, 1.5, g)
    # two-column layout. left: consumer data. right: bill data
    lx, rx = 30, 320

    def kv(x, y, lab, val, bold=False, lw=100):
        p.t(x, y, lab + " :", "Georgia", 8.5)
        p.t(x + lw, y, val, "Georgia-B" if bold else "Georgia", 9)

    p.t(lx, 86, "CONSUMER DETAILS", "Georgia-B", 9, g)
    p.t(rx, 86, "BILL DETAILS", "Georgia-B", 9, g)
    kv(lx, 104, L["consumer_number"], s["consumer_no"], True, 85)
    kv(lx, 120, L["consumer_name"], s["name"], True, 85)
    p.t(lx, 136, L["service_address"] + " :", "Georgia", 8.5)
    for i, ln in enumerate(s["addr"]):
        p.t(lx + 85, 136 + i * 12, ln, "Georgia", 9)
    yy = 136 + len(s["addr"]) * 12 + 4
    kv(lx, yy, "Mobile", s["phone"], False, 85)
    kv(lx, yy + 16, "Electrical Section", s["subdiv"], False, 85)
    kv(rx, 104, L["bill_date"], DT(s, s["bill_date"]), True, 110)
    kv(rx, 120, L["due_date"], DT(s, s["due"]), True, 110)
    kv(rx, 136, L["ps"], DT(s, s["ps"]), False, 110)
    kv(rx, 152, L["pe"], DT(s, s["pe"]), False, 110)
    kv(rx, 168, L["tariff"], s["tariff"], False, 110)
    kv(rx, 184, "Meter No.", s["meter"], False, 110)
    p.line(30, 214, W - 30, 214, 0.5)
    # readings
    y = 226
    p.t(30, y, "Meter reading and consumption", "Georgia-B", 9, g)
    xs = [30, 190, 350, W - 30]
    p.box(30, y + 6, W - 60, 17, g)
    for i, h in enumerate([L["prev"], L["curr"], L["units"]]):
        p.t(xs[i] + 8, y + 18, h, "Georgia-B", 8.5)
    p.box(30, y + 23, W - 60, 19, g)
    for i, v in enumerate([str(s["prev"]), str(s["curr"]), str(s["units"]) + " kWh"]):
        p.t(xs[i] + 8, y + 36, v, "Georgia", 9.5)
    p.line(xs[1], y + 6, xs[1], y + 42, 0.5, g)
    p.line(xs[2], y + 6, xs[2], y + 42, 0.5, g)
    # charges: two column, simple label: amount lines on left and total box right
    y = 300
    p.t(30, y, "Charges", "Georgia-B", 9, g)
    rows = (
        [(L["fixed"], cl["fixed"]), (L["energy"], cl["energy"])]
        + cl["others"]
        + [(L["taxes"], cl["tax"])]
    )
    for i, (lab, amt) in enumerate(rows):
        yy = y + 20 + i * 17
        p.t(40, yy, lab, "Georgia", 9.5)
        p.t(300, yy, M(s, amt), "Georgia", 9.5, a="r")
        p.line(40, yy + 4, 305, yy + 4, 0.3, HexColor("#999999"), [1, 2])
    # right: energy slabs
    p.t(340, y, "Energy charge calculation (telescopic)", "Georgia-B", 9, g)
    for i, r in enumerate(cl["slabs"]):
        yy = y + 20 + i * 14
        p.t(340, yy, f"{r['frm']} - {r['to']}", "Georgia", 8.5)
        p.t(420, yy, f"{r['units']} x {r['rate']}", "Georgia", 8.5)
        p.t(W - 30, yy, M(s, r["amt"]), "Georgia", 8.5, a="r")
    yt = y + 20 + len(rows) * 17 + 12
    p.box(30, yt, W - 60, 30, g, HexColor("#e8f5e9"), 1.2)
    p.t(40, yt + 20, L["total"], "Georgia-B", 12)
    p.t(W - 40, yt + 20, M(s, cl["total"]), "Georgia-B", 13, a="r")
    p.t(
        30,
        yt + 52,
        "Pay through the KSEB mobile app, akshaya centres or the section office counter. Last date shown above; disconnection follows non-payment.",
        "Georgia",
        7.5,
        HexColor("#444444"),
    )


# =========================================================== 04 PVVNL / UPPCL (Uttar Pradesh)
def draw04(s, p):
    cl, L = s["calc"], s["L"]
    red = HexColor("#a31d1d")
    p.t(30, 36, "Paschimanchal Vidyut Vitran Nigam Limited (PVVNL)", "Trebuchet-B", 15, red)
    p.t(30, 51, "A unit of UPPCL - Uttar Pradesh Power Corporation Limited", "Trebuchet", 9)
    p.t(30, 64, s["board_addr"], "Trebuchet", 8)
    p.t(W - 30, 36, "Electricity Bill / Vidyut Bill", "Trebuchet-B", 11, a="r")
    p.t(W - 30, 51, "Toll free helpline: " + s["helpline"], "Trebuchet", 8.5, a="r")
    p.line(30, 74, W - 30, 74, 2.5, red)
    # label: value lines
    y = 96
    pairs = [
        (L["consumer_number"], s["consumer_no"]),
        (L["consumer_name"], s["name"]),
    ]
    for i, (lab, val) in enumerate(pairs):
        p.t(30, y + i * 16, lab, "Trebuchet", 9.5)
        p.t(165, y + i * 16, ": " + val, "Trebuchet-B", 10)
    p.t(30, y + 32, L["service_address"], "Trebuchet", 9.5)
    for i, ln in enumerate(s["addr"]):
        p.t(165, y + 32 + i * 12.5, ": " + ln if i == 0 else "  " + ln, "Trebuchet", 9.5)
    y2 = y + 32 + len(s["addr"]) * 12.5 + 8
    rows = [
        (L["bill_no"], s["bill_no"]),
        (L["ps"], DT(s, s["ps"])),
        (L["pe"], DT(s, s["pe"])),
        (L["bill_date"], DT(s, s["bill_date"])),
        (L["due_date"], DT(s, s["due"])),
        (L["tariff"], s["tariff"]),
        ("Sanctioned Load", "2 kW"),
    ]
    for i, (lab, val) in enumerate(rows):
        p.t(30, y2 + i * 15, lab, "Trebuchet", 9.5)
        p.t(165, y2 + i * 15, ": " + val, "Trebuchet", 9.5)
    # readings
    y = y2 + len(rows) * 15 + 14
    p.t(30, y, "Meter Reading", "Trebuchet-B", 9.5, red)
    xs = [30, 160, 290, 420]
    heads = ["Meter Number", L["prev"], L["curr"], L["units"]]
    p.box(30, y + 6, W - 60, 17, black, HexColor("#f5dede"))
    for i, h in enumerate(heads):
        p.t(xs[i] + 6, y + 18, h, "Trebuchet-B", 8.5)
    p.box(30, y + 23, W - 60, 19, black)
    for i, v in enumerate([s["meter"], str(s["prev"]), str(s["curr"]), str(s["units"])]):
        p.t(xs[i] + 6, y + 36, v, "Trebuchet", 9.5)
    for cx in xs[1:]:
        p.line(cx, y + 6, cx, y + 42, 0.5)
    # charges table with amount column
    y = y + 70
    p.box(30, y, W - 60, 18, black, red)
    p.t(36, y + 12.5, "Sl.", "Trebuchet-B", 8.5, white)
    p.t(60, y + 12.5, "Particulars of charges", "Trebuchet-B", 8.5, white)
    p.t(W - 36, y + 12.5, "Amount (Rs.)", "Trebuchet-B", 8.5, white, "r")
    rows = (
        [(L["fixed"], cl["fixed"]), (L["energy"], cl["energy"])]
        + cl["others"]
        + [(L["taxes"], cl["tax"]), ("Arrears / Adjustment", D(0))]
    )
    for i, (lab, amt) in enumerate(rows):
        yy = y + 18 + i * 17
        p.box(30, yy, W - 60, 17, black, None, 0.4)
        p.t(38, yy + 12, str(i + 1), "Trebuchet", 9)
        p.t(60, yy + 12, lab, "Trebuchet", 9.5)
        p.t(W - 36, yy + 12, M(s, amt), "Trebuchet", 9.5, a="r")
    yy = y + 18 + len(rows) * 17
    p.box(30, yy, W - 60, 24, black, HexColor("#fde9e9"), 1)
    p.t(60, yy + 16, L["total"], "Trebuchet-B", 11)
    p.t(W - 36, yy + 16, M(s, cl["total"]), "Trebuchet-B", 11.5, a="r")
    p.t(
        30,
        yy + 42,
        "Energy charge slabs applied: "
        + "; ".join(f"{r['frm']}-{r['to']} units @ {r['rate']}" for r in cl["slabs"]),
        "Trebuchet",
        7.5,
        HexColor("#444444"),
    )
    p.t(
        30,
        yy + 54,
        "GSTIN of the Nigam: "
        + s["gstin"]
        + ". Pay at any Jan Sewa Kendra, UPPCL app or bank counter.",
        "Trebuchet",
        7.5,
        HexColor("#444444"),
    )


# =========================================================== 05 WBSEDCL (West Bengal)
def draw05(s, p):
    cl, L = s["calc"], s["L"]
    blue = HexColor("#1a4f8b")
    p.t(
        W / 2,
        34,
        "WEST BENGAL STATE ELECTRICITY DISTRIBUTION COMPANY LIMITED",
        "Times-B",
        13.5,
        blue,
        "c",
    )
    p.t(
        W / 2,
        48,
        "(WBSEDCL)   -   A Government of West Bengal Enterprise",
        "Times",
        9.5,
        black,
        "c",
    )
    p.t(W / 2, 60, s["board_addr"] + ", West Bengal", "Times", 8.5, black, "c")
    p.box(30, 70, W - 60, 20, blue, blue)
    p.t(W / 2, 84, "ELECTRICITY BILL", "Times-B", 11, white, "c")
    # boxed grid: 3 columns, label: value inside box
    items = [
        (L["consumer_number"], s["consumer_no"]),
        (L["bill_date"], DT(s, s["bill_date"])),
        (L["due_date"], DT(s, s["due"])),
        (L["ps"], DT(s, s["ps"])),
        (L["pe"], DT(s, s["pe"])),
        (L["tariff"], s["tariff"]),
    ]
    cw, ch, y0 = (W - 60) / 3, 36, 96
    for i, (lab, val) in enumerate(items):
        r, c_ = divmod(i, 3)
        x, y = 30 + c_ * cw, y0 + r * ch
        p.box(x, y, cw, ch, blue)
        p.t(x + 6, y + 14, lab + ":", "Times", 8.5)
        p.t(x + 6, y + 28, val, "Times-B", 10)
    # customer block box
    y = y0 + 2 * ch + 10
    p.box(30, y, (W - 60) * 0.62, 70, blue)
    p.t(36, y + 14, L["consumer_name"] + ": " + s["name"], "Times-B", 10.5)
    p.t(36, y + 29, L["service_address"] + ":", "Times", 9)
    for i, ln in enumerate(s["addr"]):
        p.t(110, y + 29 + i * 12.5, ln, "Times", 10)
    p.box(30 + (W - 60) * 0.62, y, (W - 60) * 0.38, 70, blue)
    xx = 30 + (W - 60) * 0.62 + 6
    p.t(xx, y + 14, "Meter No.: " + s["meter"], "Times", 9.5)
    p.t(xx, y + 29, "Phase: Single", "Times", 9.5)
    p.t(xx, y + 44, "Customer Care: " + s["helpline"], "Times", 9)
    p.t(xx, y + 58, "Office: " + s["subdiv"], "Times", 9)
    # readings
    y += 90
    xs = [30, 190, 350]
    p.box(30, y, W - 60, 17, blue, HexColor("#dce8f5"))
    for i, h in enumerate([L["prev"], L["curr"], L["units"]]):
        p.t(xs[i] + 8, y + 12, h, "Times-B", 9.5)
    p.box(30, y + 17, W - 60, 19, blue)
    for i, v in enumerate([str(s["prev"]), str(s["curr"]), str(s["units"])]):
        p.t(xs[i] + 8, y + 31, v, "Times", 10.5)
    p.line(xs[1], y, xs[1], y + 36, 0.5, blue)
    p.line(xs[2], y, xs[2], y + 36, 0.5, blue)
    # charges
    y += 54
    p.box(30, y, W - 60, 17, blue, HexColor("#dce8f5"))
    p.t(36, y + 12, "Particulars", "Times-B", 9.5)
    p.t(W - 36, y + 12, "Amount", "Times-B", 9.5, a="r")
    rows = (
        [(L["fixed"], cl["fixed"]), (L["energy"], cl["energy"])]
        + cl["others"]
        + [(L["taxes"], cl["tax"])]
    )
    for i, (lab, amt) in enumerate(rows):
        yy = y + 17 + i * 17
        p.box(30, yy, W - 60, 17, blue, None, 0.4)
        p.t(36, yy + 12, lab, "Times", 10)
        p.t(W - 36, yy + 12, M(s, amt), "Times", 10, a="r")
    yy = y + 17 + len(rows) * 17
    p.box(30, yy, W - 60, 24, blue, HexColor("#fff3c4"), 1)
    p.t(36, yy + 16, L["total"], "Times-B", 11.5)
    p.t(W - 36, yy + 16, M(s, cl["total"]), "Times-B", 12, a="r")
    p.t(
        30,
        yy + 42,
        "Rate slabs: "
        + "; ".join(f"{r['frm']}-{r['to']} @ {r['rate']}" for r in cl["slabs"])
        + " per unit.",
        "Times",
        8.5,
    )
    p.t(
        30,
        yy + 55,
        "Pay in cash or by cheque at the Customer Care Centre. Bank: Example Bank, A/c "
        + s["bank_ac"]
        + ", IFSC "
        + s["ifsc"]
        + ".",
        "Times",
        8.5,
    )


# =========================================================== 06 Tata Power-DDL (Delhi)
def draw06(s, p):
    cl, L = s["calc"], s["L"]
    ind, grey = HexColor("#2c3e8f"), HexColor("#eef0f8")
    p.t(30, 38, "Tata Power-DDL", "Verdana-B", 17, ind)
    p.t(30, 52, "Tata Power Delhi Distribution Limited", "Verdana", 8.5)
    p.t(30, 63, s["board_addr"] + ", New Delhi  |  GSTIN " + s["gstin"], "Verdana", 7)
    p.t(W - 30, 38, "Your electricity bill", "Verdana-B", 11, a="r")
    p.t(W - 30, 52, "Helpline " + s["helpline"], "Verdana", 8.5, a="r")
    # big card: amount
    p.box(30, 78, 250, 62, None, ind)
    p.t(42, 96, L["total"], "Verdana", 8.5, white)
    p.t(42, 124, M(s, cl["total"]), "Verdana-B", 22, white)
    p.box(290, 78, W - 320, 62, None, grey)
    p.t(302, 96, L["due_date"], "Verdana", 8.5)
    p.t(302, 120, DT(s, s["due"]), "Verdana-B", 14, ind)
    p.t(
        302,
        133,
        "After due date pay " + M(s, s["late_total"]) + " (incl. late payment surcharge)",
        "Verdana",
        7,
    )

    # cards with label above value
    def card(x, y, w, lab, val, big=False):
        p.t(x, y, lab, "Verdana", 7, HexColor("#555555"))
        p.t(x, y + 13, val, "Verdana-B", 10.5 if big else 9)

    card(30, 164, 160, L["consumer_number"], s["consumer_no"], True)
    card(200, 164, 160, L["bill_date"], DT(s, s["bill_date"]))
    card(370, 164, 190, "Tariff Category", s["tariff"])
    card(30, 202, 160, L["period_label"], DT(s, s["ps"]) + " to " + DT(s, s["pe"]))
    card(370, 202, 190, "Meter No.", s["meter"])
    p.line(30, 238, W - 30, 238, 0.6, ind)
    p.t(30, 254, L["consumer_name"], "Verdana", 7, HexColor("#555555"))
    p.t(30, 267, s["name"], "Verdana-B", 10)
    p.t(30, 286, L["service_address"], "Verdana", 7, HexColor("#555555"))
    for i, ln in enumerate(s["addr"]):
        p.t(30, 299 + i * 12, ln, "Verdana", 9)
    p.t(370, 254, "Contact on record", "Verdana", 7, HexColor("#555555"))
    p.t(370, 267, s["phone"], "Verdana", 9)
    p.t(370, 280, s["email"], "Verdana", 8.5)
    # readings
    y = 346
    p.box(30, y, W - 60, 18, None, grey)
    xs = [30, 170, 310, 440]
    for i, h in enumerate([L["prev"], L["curr"], "Multiplier", L["units"]]):
        p.t(xs[i] + 8, y + 12, h, "Verdana-B", 8)
    for i, v in enumerate([str(s["prev"]), str(s["curr"]), "1", str(s["units"])]):
        p.t(xs[i] + 8, y + 34, v, "Verdana", 10)
    # charges
    y = 400
    p.t(30, y, "Bill details", "Verdana-B", 9.5, ind)
    p.line(30, y + 5, W - 30, y + 5, 1, ind)
    rows = (
        [(L["fixed"], cl["fixed"]), (L["energy"], cl["energy"])]
        + cl["others"]
        + [(L["taxes"], cl["tax"])]
    )
    for i, (lab, amt) in enumerate(rows):
        yy = y + 22 + i * 17
        p.t(36, yy, lab, "Verdana", 9)
        p.t(W - 36, yy, M(s, amt), "Verdana", 9, a="r")
    yy = y + 22 + len(rows) * 17
    p.line(30, yy - 11, W - 30, yy - 11, 0.5)
    p.t(36, yy + 6, L["total"], "Verdana-B", 10)
    p.t(W - 36, yy + 6, M(s, cl["total"]), "Verdana-B", 10, a="r")
    p.t(
        30,
        yy + 34,
        "Energy slabs: "
        + "; ".join(f"{r['frm']}-{r['to']} units @ {r['rate']}" for r in cl["slabs"]),
        "Verdana",
        7,
        HexColor("#555555"),
    )
    p.t(
        30,
        yy + 45,
        "Pay on the website, app or any authorised centre. Reference for NEFT: "
        + s["bank_ac"]
        + " / "
        + s["ifsc"]
        + " (Example Bank).",
        "Verdana",
        7,
        HexColor("#555555"),
    )


# =========================================================== 07 APSPDCL (Andhra Pradesh)
def draw07(s, p):
    cl, L = s["calc"], s["L"]
    f, fb, sz = "Courier", "Courier-B", 9.5
    p.t(W / 2, 36, "APSPDCL", fb, 16, black, "c")
    p.t(W / 2, 51, "SOUTHERN POWER DISTRIBUTION COMPANY OF ANDHRA PRADESH LTD", fb, 9.5, black, "c")
    p.t(W / 2, 63, s["board_addr"], f, 8.5, black, "c")
    p.t(W / 2, 74, "Customer care " + s["helpline"], f, 8.5, black, "c")
    p.line(30, 82, W - 30, 82, 0.8, black, [3, 2])

    def kv(y, lab, val, bold=False):
        p.t(30, y, lab, f, sz)
        p.t(262, y, ": " + val, fb if bold else f, sz)

    lines = [
        (L["consumer_number"], s["consumer_no"], True),
        (L["consumer_name"], s["name"], True),
    ]
    y = 102
    for lab, val, b in lines:
        kv(y, lab, val, b)
        y += 14
    p.t(30, y, L["service_address"], f, sz)
    for i, ln in enumerate(s["addr"]):
        p.t(262, y + i * 12, (": " if i == 0 else "  ") + ln, f, sz)
    y += len(s["addr"]) * 12 + 4
    for lab, val in [
        (L["tariff"], s["tariff"]),
        ("Meter Number", s["meter"]),
        (L["ps"], DT(s, s["ps"])),
        (L["pe"], DT(s, s["pe"])),
        (L["bill_date"], DT(s, s["bill_date"])),
        (L["due_date"], DT(s, s["due"])),
    ]:
        kv(y, lab, val)
        y += 14
    p.line(30, y, W - 30, y, 0.8, black, [3, 2])
    y += 18
    p.t(30, y, f"{L['prev']:<20}{L['curr']:<20}{L['units']}", fb, sz)
    y += 14
    p.t(30, y, f"{s['prev']:<20}{s['curr']:<20}{s['units']}", f, sz)
    y += 10
    p.line(30, y, W - 30, y, 0.8, black, [3, 2])
    y += 20
    p.t(30, y, "DESCRIPTION", fb, sz)
    p.t(W - 30, y, "AMOUNT", fb, sz, a="r")
    y += 6
    p.line(30, y, W - 30, y, 0.5)
    rows = [(L["fixed"], cl["fixed"])]
    for r in cl["slabs"]:
        rows.append((f"  Energy slab {r['frm']}-{r['to']} @ {r['rate']}", r["amt"]))
    rows.append((L["energy"], cl["energy"]))
    rows.extend(cl["others"])
    rows.append((L["taxes"], cl["tax"]))
    for i, (lab, amt) in enumerate(rows):
        y += 15
        p.t(30, y, lab, f, sz)
        p.t(W - 30, y, M(s, amt), f, sz, a="r")
    y += 8
    p.line(30, y, W - 30, y, 0.8)
    y += 18
    p.t(30, y, L["total"], fb, 11)
    p.t(W - 30, y, M(s, cl["total"]), fb, 11, a="r")
    y += 6
    p.line(30, y, W - 30, y, 0.8)
    y += 24
    p.t(
        30,
        y,
        "Note: slab lines are for information; the Energy Charges line gives the amount charged.",
        f,
        7.5,
    )
    p.t(
        30,
        y + 11,
        "Pay at Mee Seva, AP online portal, or Example Bank A/c "
        + s["bank_ac"]
        + " IFSC "
        + s["ifsc"],
        f,
        7.5,
    )


# =========================================================== 08 Torrent Power (Gujarat)
def draw08(s, p):
    cl, L = s["calc"], s["L"]
    og, dk = HexColor("#e65100"), HexColor("#333333")
    p.box(0, 0, 175, H, None, HexColor("#fff3e0"))
    # left panel: company and customer
    p.t(16, 40, "Torrent Power", "Narrow-B", 20, og)
    p.t(16, 54, "Torrent Power Limited", "Narrow", 9.5)
    p.t(16, 66, "Gujarat distribution", "Narrow", 9.5)
    p.t(16, 86, "Regd. Office:", "Narrow-B", 8.5)
    a1, a2 = s["board_addr"].split(", Ahmedabad")
    p.t(16, 97, a1 + ",", "Narrow", 8.5)
    p.t(16, 108, "Ahmedabad" + a2, "Narrow", 8.5)
    p.t(16, 119, "GSTIN " + s["gstin"], "Narrow", 8.5)
    p.t(16, 134, "Helpline " + s["helpline"], "Narrow", 8.5)
    p.t(16, 148, s["board_email"], "Narrow", 8.5)
    p.line(16, 160, 160, 160, 0.8, og)
    p.t(16, 178, "CUSTOMER", "Narrow-B", 9, og)
    p.t(16, 192, L["consumer_name"], "Narrow", 8)
    p.t(16, 204, s["name"], "Narrow-B", 11)
    p.t(16, 222, L["service_address"], "Narrow", 8)
    for i, ln in enumerate(s["addr"]):
        p.t(16, 234 + i * 12, ln, "Narrow", 10)
    yy = 234 + len(s["addr"]) * 12 + 10
    p.t(16, yy, "E-mail", "Narrow", 8)
    p.t(16, yy + 11, s["email"], "Narrow", 9)
    p.t(16, yy + 28, L["consumer_number"], "Narrow", 8)
    p.t(16, yy + 40, s["consumer_no"], "Narrow-B", 11)
    p.t(16, yy + 58, "Meter No.", "Narrow", 8)
    p.t(16, yy + 70, s["meter"], "Narrow", 10)
    p.t(16, yy + 88, "Contact " + s["subdiv"], "Narrow", 8.5)
    # right panel
    X = 195
    RW = W - 30 - X
    p.t(X, 40, "ELECTRICITY BILL", "Narrow-B", 18, dk)
    p.t(W - 30, 40, "Bill No. " + s["bill_no"], "Narrow", 9.5, a="r")
    p.line(X, 48, W - 30, 48, 2, og)

    def kv(x, y, lab, val):
        p.t(x, y, lab, "Narrow", 8.5, HexColor("#666666"))
        p.t(x, y + 12, val, "Narrow-B", 11)

    kv(X, 68, L["bill_date"], DT(s, s["bill_date"]))
    kv(X + 120, 68, L["due_date"], DT(s, s["due"]))
    kv(X + 240, 68, L["tariff"], "")
    p.t(X + 240, 80, s["tariff"], "Narrow-B", 10.5)
    kv(X, 104, L["ps"], DT(s, s["ps"]))
    kv(X + 120, 104, L["pe"], DT(s, s["pe"]))
    # readings table
    y = 148
    p.t(X, y - 5, "Meter reading", "Narrow-B", 10, og)
    xs = [X, X + 90, X + 180, X + 270]
    p.box(X, y, RW, 16, None, og)
    for i, h in enumerate([L["prev"], L["curr"], L["units"], "Meter No."]):
        p.t(xs[i] + 6, y + 11.5, h, "Narrow-B", 9, white)
    p.box(X, y + 16, RW, 18, dk, None, 0.5)
    for i, v in enumerate([str(s["prev"]), str(s["curr"]), str(s["units"]), s["meter"]]):
        p.t(xs[i] + 6, y + 29, v, "Narrow", 10)
    # charges
    y = 215
    p.t(X, y, "Description", "Narrow-B", 10, og)
    p.t(W - 30, y, "Amount", "Narrow-B", 10, og, "r")
    p.line(X, y + 4, W - 30, y + 4, 0.8, og)
    rows = (
        [(L["fixed"], cl["fixed"]), (L["energy"], cl["energy"])]
        + cl["others"]
        + [(L["taxes"], cl["tax"])]
    )
    for i, (lab, amt) in enumerate(rows):
        yy = y + 20 + i * 17
        p.t(X, yy, lab, "Narrow", 10)
        p.t(W - 30, yy, M(s, amt), "Narrow", 10, a="r")
    yy = y + 20 + len(rows) * 17
    p.line(X, yy - 11, W - 30, yy - 11, 0.5)
    p.box(X, yy - 4, RW, 26, None, HexColor("#ffe0b2"))
    p.t(X + 6, yy + 14, L["total"], "Narrow-B", 12)
    p.t(W - 36, yy + 14, M(s, cl["total"]), "Narrow-B", 13, a="r")
    p.t(
        X,
        yy + 44,
        "Energy slabs: "
        + "; ".join(f"{r['frm']}-{r['to']} units @ {r['rate']}" for r in cl["slabs"]),
        "Narrow",
        8.5,
        HexColor("#555555"),
    )
    p.t(
        X,
        yy + 56,
        "Pay at the website, app, or any collection centre. NEFT: Example Bank "
        + s["bank_ac"]
        + " / "
        + s["ifsc"],
        "Narrow",
        8.5,
        HexColor("#555555"),
    )


# =========================================================== 09 CESC (Kolkata)
def draw09(s, p):
    cl, L = s["calc"], s["L"]
    mar = HexColor("#7b1e3a")
    # vertical strip on the left with label above value, right with charges
    p.t(30, 36, "CESC Limited", "Georgia-B", 18, mar)
    p.t(30, 51, "An RP-Sanjiv Goenka Group Company", "Georgia", 8.5)
    p.t(30, 63, s["board_addr"], "Georgia", 8)
    p.t(W - 30, 36, "Consumer Bill", "Georgia-B", 12, a="r")
    p.t(W - 30, 51, "Helpline " + s["helpline"], "Georgia", 8.5, a="r")
    p.t(W - 30, 63, "GSTIN " + s["gstin"], "Georgia", 8, a="r")
    p.line(30, 72, W - 30, 72, 2, mar)
    # strip
    x, w = 30, 205
    p.box(x, 82, w, 530, HexColor("#cfcfcf"), HexColor("#f7eef1"), 0.6)
    items = [
        (L["consumer_number"], s["consumer_no"], "Georgia-B", 10.5),
        (L["consumer_name"], s["name"], "Georgia-B", 10),
        (L["service_address"], None, None, None),
    ]
    y = 100
    p.t(x + 8, y, items[0][0], "Georgia", 7.5, HexColor("#666666"))
    p.t(x + 8, y + 13, items[0][1], "Georgia-B", 10.5)
    y += 34
    p.t(x + 8, y, items[1][0], "Georgia", 7.5, HexColor("#666666"))
    p.t(x + 8, y + 13, items[1][1], "Georgia-B", 10)
    y += 34
    p.t(x + 8, y, items[2][0], "Georgia", 7.5, HexColor("#666666"))
    for i, ln in enumerate(s["addr"]):
        p.t(x + 8, y + 13 + i * 12, ln, "Georgia", 9)
    y += 13 + len(s["addr"]) * 12 + 14
    for lab, val in [
        (L["tariff"], s["tariff"]),
        (L["bill_date"], DT(s, s["bill_date"])),
        (L["due_date"], DT(s, s["due"])),
        (L["ps"], DT(s, s["ps"])),
        (L["pe"], DT(s, s["pe"])),
        ("Meter Number", s["meter"]),
        ("Branch office", s["subdiv"]),
    ]:
        p.t(x + 8, y, lab, "Georgia", 7.5, HexColor("#666666"))
        p.t(x + 8, y + 13, val, "Georgia-B" if lab != "Branch office" else "Georgia", 9.5)
        y += 33
    # right
    rx = 255
    rw = W - 30 - rx
    p.t(rx, 100, "Meter readings", "Georgia-B", 10, mar)
    xs = [rx, rx + 80, rx + 160, rx + 235]
    p.box(rx, 108, rw, 18, mar, HexColor("#f0dce3"))
    for i, h in enumerate([L["prev"], L["curr"], "Multiplier", L["units"]]):
        p.t(xs[i] + 5, 120, h, "Georgia-B", 8)
    p.box(rx, 126, rw, 20, mar)
    for i, v in enumerate([str(s["prev"]), str(s["curr"]), "1", str(s["units"])]):
        p.t(xs[i] + 5, 140, v, "Georgia", 9.5)
    for cx in xs[1:]:
        p.line(cx, 108, cx, 146, 0.5, mar)
    p.t(rx, 180, "Statement of charges", "Georgia-B", 10, mar)
    p.line(rx, 186, W - 30, 186, 1, mar)
    rows = (
        [(L["fixed"], cl["fixed"]), (L["energy"], cl["energy"])]
        + cl["others"]
        + [(L["taxes"], cl["tax"])]
    )
    for i, (lab, amt) in enumerate(rows):
        yy = 204 + i * 18
        p.t(rx + 4, yy, lab, "Georgia", 9.5)
        p.t(W - 34, yy, M(s, amt), "Georgia", 9.5, a="r")
        p.line(rx, yy + 5, W - 30, yy + 5, 0.3, HexColor("#bbbbbb"))
    yy = 204 + len(rows) * 18 + 10
    p.box(rx, yy, rw, 30, mar, HexColor("#f0dce3"), 1.2)
    p.t(rx + 6, yy + 20, L["total"], "Georgia-B", 11)
    p.t(W - 36, yy + 20, M(s, cl["total"]), "Georgia-B", 12.5, a="r")
    p.t(rx, yy + 52, "Energy charge slabs", "Georgia-B", 9, mar)
    for i, r in enumerate(cl["slabs"]):
        p.t(
            rx + 4,
            yy + 66 + i * 12,
            f"{r['frm']} to {r['to']} units  :  {r['units']} x {r['rate']}",
            "Georgia",
            8.5,
        )
        p.t(W - 34, yy + 66 + i * 12, M(s, r["amt"]), "Georgia", 8.5, a="r")
    p.t(
        rx,
        yy + 66 + len(cl["slabs"]) * 12 + 22,
        "Payment: Example Bank A/c "
        + s["bank_ac"]
        + ", IFSC "
        + s["ifsc"]
        + "; online; at any CESC counter.",
        "Georgia",
        7.5,
        HexColor("#555555"),
    )


# =========================================================== 10 DHBVN (Haryana)
def draw10(s, p):
    cl, L = s["calc"], s["L"]
    gr = HexColor("#2e7d32")
    p.t(30, 34, "DAKSHIN HARYANA BIJLI VITRAN NIGAM (DHBVN)", "Verdana-B", 13, gr)
    p.t(30, 48, "Government of Haryana Undertaking  -  Haryana", "Verdana", 8)
    p.t(30, 60, s["board_addr"], "Verdana", 7.5)
    p.t(W - 30, 34, "Bijli Bill", "Verdana-B", 14, a="r")
    p.t(W - 30, 48, "Toll free: " + s["helpline"], "Verdana", 8, a="r")
    p.line(30, 68, W - 30, 68, 1.5, gr)

    # two rows of ruled "form" fields
    def row(y, pairs):
        n = len(pairs)
        cw = (W - 60) / n
        p.box(30, y, W - 60, 24, gr, None, 0.6)
        for i, (lab, val) in enumerate(pairs):
            x = 30 + i * cw
            if i:
                p.line(x, y, x, y + 24, 0.5, gr)
            p.t(x + 4, y + 9, lab, "Verdana", 6.5, HexColor("#555555"))
            p.t(x + 4, y + 20, val, "Verdana-B", 8.5)

    row(
        80,
        [
            (L["consumer_number"], s["consumer_no"]),
            (L["bill_no"], s["bill_no"]),
            (L["bill_date"], DT(s, s["bill_date"])),
        ],
    )
    row(
        104,
        [(L["ps"], DT(s, s["ps"])), (L["pe"], DT(s, s["pe"])), (L["due_date"], DT(s, s["due"]))],
    )
    row(128, [(L["tariff"], s["tariff"]), ("Sanctioned Load", "3 kW"), ("Meter No.", s["meter"])])
    p.box(30, 160, W - 60, 74, gr)
    p.t(36, 174, L["consumer_name"] + ":", "Verdana", 8)
    p.t(140, 174, s["name"], "Verdana-B", 10)
    p.t(36, 190, L["service_address"] + ":", "Verdana", 8)
    for i, ln in enumerate(s["addr"]):
        p.t(140, 190 + i * 12, ln, "Verdana", 9)
    p.t(W - 36, 174, "Mobile: " + s["phone"], "Verdana", 8.5, a="r")
    p.t(W - 36, 224, "Sub-division: " + s["subdiv"], "Verdana", 7.5, a="r")
    # readings
    y = 252
    p.t(30, y, "Reading details", "Verdana-B", 9, gr)
    xs = [30, 190, 350]
    p.box(30, y + 6, W - 60, 17, gr, HexColor("#e8f5e9"))
    for i, h in enumerate([L["prev"], L["curr"], L["units"]]):
        p.t(xs[i] + 6, y + 18, h, "Verdana-B", 8)
    p.box(30, y + 23, W - 60, 19, gr)
    for i, v in enumerate([str(s["prev"]), str(s["curr"]), str(s["units"])]):
        p.t(xs[i] + 6, y + 37, v, "Verdana", 9.5)
    p.line(xs[1], y + 6, xs[1], y + 42, 0.5, gr)
    p.line(xs[2], y + 6, xs[2], y + 42, 0.5, gr)
    # charges table with amounts (no currency symbol, no commas)
    y = 322
    p.box(30, y, W - 60, 18, gr, gr)
    p.t(36, y + 12.5, "Sr.", "Verdana-B", 8, white)
    p.t(66, y + 12.5, "Head", "Verdana-B", 8, white)
    p.t(W - 36, y + 12.5, "Amount", "Verdana-B", 8, white, "r")
    rows = (
        [(L["fixed"], cl["fixed"]), (L["energy"], cl["energy"])]
        + cl["others"]
        + [(L["taxes"], cl["tax"])]
    )
    for i, (lab, amt) in enumerate(rows):
        yy = y + 18 + i * 17
        p.box(30, yy, W - 60, 17, gr, None, 0.4)
        p.t(38, yy + 12, str(i + 1), "Verdana", 8.5)
        p.t(66, yy + 12, lab, "Verdana", 8.5)
        p.t(W - 36, yy + 12, M(s, amt), "Verdana", 8.5, a="r")
    yy = y + 18 + len(rows) * 17
    p.box(30, yy, W - 60, 24, gr, HexColor("#e8f5e9"), 1)
    p.t(66, yy + 16, L["total"], "Verdana-B", 9.5)
    p.t(W - 36, yy + 16, M(s, cl["total"]), "Verdana-B", 10, a="r")
    p.box(30, yy + 24, W - 60, 20, gr, None, 0.6)
    p.t(66, yy + 37, "Amount payable after due date (with surcharge)", "Verdana", 8)
    p.t(W - 36, yy + 37, M(s, s["late_total"]), "Verdana", 8.5, a="r")
    p.t(
        30,
        yy + 64,
        "Energy slabs: "
        + "; ".join(f"{r['frm']}-{r['to']} units @ {r['rate']}" for r in cl["slabs"]),
        "Verdana",
        7,
        HexColor("#555555"),
    )
    p.t(
        30,
        yy + 75,
        "Pay at any Haryana Sarkar counter / online. Bank: Example Bank A/c "
        + s["bank_ac"]
        + " IFSC "
        + s["ifsc"],
        "Verdana",
        7,
        HexColor("#555555"),
    )


# ---------------------------------------------------------------- the ten specs
def common_labels(**kw):
    return kw


SPECS = []

# 01 MSEDCL
SPECS.append(
    build(
        {
            "nn": "01",
            "slug": "msedcl",
            "fn": draw01,
            "board": "MSEDCL",
            "state": "Maharashtra",
            "board_addr": "Prakashgad, Bandra (East), Mumbai - 400051",
            "gstin": "27AAADM1234E1Z7",
            "helpline": "90000 00031",
            "subdiv": "Kothrud Sub-Division, Pune",
            "bill_no": "0026-1103-98712",
            "bank_ac": "0000 7716 2034",
            "ifsc": "ZZZZ0000412",
            "bu": "4128",
            "consumer_no": "001204587631",
            "name": "Vasant Dhondiba Pawar",
            "addr": ["Flat 12, Shreeram Apartments", "Karve Road, Kothrud", "Pune - 411038"],
            "pin": "411038",
            "meter": "ZZ3318264",
            "phone": None,
            "email": None,
            "ps": date(2026, 10, 14),
            "pe": date(2026, 11, 13),
            "bill_date": date(2026, 11, 16),
            "due": date(2026, 11, 30),
            "prev": 11482,
            "units": 286,
            "tariff": "LT I Residential",
            "fixed": D("128.00"),
            "slabs": [(0, 100, "4.71"), (100, 300, "10.29")],
            "others": [
                ("Wheeling Charge", D(286) * D("1.17")),
                ("Fuel Adjustment Charge", D(286) * D("0.45")),
            ],
            "tax_rate": "0.16",
            "mstyle": ("", True, 2),
            "dstyle": "dd-mm-yyyy",
            "L": {
                "consumer_number": "Consumer No.",
                "consumer_name": "Consumer Name",
                "service_address": "Service Address",
                "ps": "Billing Period From",
                "pe": "Billing Period To",
                "bill_date": "Bill Date",
                "due_date": "Due Date",
                "units": "Units Consumed",
                "prev": "Previous Reading",
                "curr": "Current Reading",
                "tariff": "Tariff Category",
                "fixed": "Fixed Charges",
                "energy": "Energy Charges",
                "taxes": "Electricity Duty",
                "total": "Net Amount Payable",
            },
            "lookalikes_extra": ["Kothrud Sub-Division, Pune", "4128"],
        }
    )
)

# 02 TSSPDCL
SPECS.append(
    build(
        {
            "nn": "02",
            "slug": "tsspdcl",
            "fn": draw02,
            "board": "TSSPDCL",
            "state": "Telangana",
            "board_addr": "Corporate Office, Mint Compound, Hyderabad - 500063",
            "gstin": "36AABDT5678K1Z3",
            "helpline": "90000 00045",
            "board_email": "customercare@tsspdcl.example.com",
            "bill_title": "DOMESTIC (LT)",
            "ero": "ERO 112 - Kukatpally",
            "consumer_no": "0000 561203",
            "name": "Kothapalli Srinivas Rao",
            "addr": ["H.No. 4-17/3, Road No. 5", "KPHB Colony, Kukatpally", "Hyderabad - 500072"],
            "pin": "500072",
            "meter": "ZZ7720415",
            "phone": None,
            "email": None,
            "ps": date(2026, 10, 9),
            "pe": date(2026, 11, 8),
            "bill_date": date(2026, 11, 12),
            "due": date(2026, 11, 27),
            "prev": 48215,
            "units": 312,
            "tariff": "LT-I (A) Domestic",
            "fixed": D("50.00"),
            "slabs": [(0, 100, "1.95"), (100, 200, "3.10"), (200, 300, "4.80"), (300, 400, "6.30")],
            "others": [("Customer Charges", D("30.00")), ("FPPCA Charges", D(312) * D("0.40"))],
            "tax_rate": "0.06",
            "mstyle": ("", True, 2),
            "dstyle": "dd/mm/yyyy",
            "L": {
                "consumer_number": "Service Connection No.",
                "consumer_name": "Name of the Consumer",
                "service_address": "Address",
                "ps": "Reading From",
                "pe": "Reading To",
                "bill_date": "Bill Date",
                "due_date": "Last Date for Payment",
                "units": "Units Consumed",
                "prev": "Previous Reading",
                "curr": "Present Reading",
                "tariff": "Category",
                "fixed": "Fixed Charges",
                "energy": "Energy Charges",
                "taxes": "Electricity Duty (ED)",
                "total": "Total Bill Amount",
            },
            "lookalikes_extra": ["ERO 112 - Kukatpally"],
        }
    )
)

# 03 KSEB
SPECS.append(
    build(
        {
            "nn": "03",
            "slug": "kseb",
            "fn": draw03,
            "board": "KSEB",
            "state": "Kerala",
            "board_addr": "Vydyuthi Bhavanam, Pattom, Thiruvananthapuram - 695004",
            "gstin": "32AAADK2468L1Z1",
            "helpline": "90000 00052",
            "subdiv": "Pattom Electrical Section",
            "consumer_no": "0000118820451",
            "name": "Remya Sasidharan Nair",
            "addr": [
                "TC 14/2087(3), Pattom Palace Road",
                "Pattom P.O., Thiruvananthapuram",
                "695004",
            ],
            "pin": "695004",
            "meter": "ZZ5503189",
            "phone": "90000 00017",
            "email": None,
            "ps": date(2026, 9, 24),
            "pe": date(2026, 11, 23),
            "bill_date": date(2026, 11, 26),
            "due": date(2026, 12, 10),
            "prev": 20715,
            "units": 438,
            "tariff": "LT-1A Domestic",
            "fixed": D("120.00"),
            "slabs": [
                (0, 100, "3.50"),
                (100, 200, "4.90"),
                (200, 300, "6.40"),
                (300, 400, "7.90"),
                (400, 500, "8.80"),
            ],
            "others": [("Meter Rent", D("12.00")), ("Fuel Surcharge", D(438) * D("0.09"))],
            "tax_rate": "0.10",
            "mstyle": (RUPEE + " ", True, 2),
            "dstyle": "dd.mm.yyyy",
            "L": {
                "consumer_number": "Consumer No.",
                "consumer_name": "Name",
                "service_address": "Address",
                "ps": "Bill Period from",
                "pe": "Bill Period to",
                "bill_date": "Bill Date",
                "due_date": "Last Date of Payment",
                "units": "Consumption (Units)",
                "prev": "Previous Reading",
                "curr": "Present Reading",
                "tariff": "Tariff",
                "fixed": "Fixed Charge",
                "energy": "Energy Charge",
                "taxes": "Electricity Duty",
                "total": "Total Amount Payable",
            },
            "lookalikes_extra": ["Pattom Electrical Section"],
        }
    )
)

# 04 PVVNL
SPECS.append(
    build(
        {
            "nn": "04",
            "slug": "pvvnl",
            "fn": draw04,
            "board": "PVVNL",
            "state": "Uttar Pradesh",
            "board_addr": "Urja Bhawan, Victoria Park, Meerut - 250001",
            "gstin": "09AABDP1357M1Z9",
            "helpline": "90000 00063",
            "bill_no": "0000-5527-0034",
            "consumer_no": "0000284519",
            "name": "Omprakash Tripathi",
            "addr": ["House No. 118, Shastri Nagar", "Meerut, 250003"],
            "pin": "250003",
            "meter": "ZZ9041772",
            "phone": None,
            "email": None,
            "ps": date(2026, 10, 5),
            "pe": date(2026, 11, 4),
            "bill_date": date(2026, 11, 7),
            "due": date(2026, 11, 21),
            "prev": 33906,
            "units": 247,
            "tariff": "LMV-1 Domestic Light, Fan & Power",
            "fixed": D("110.00"),
            "slabs": [(0, 150, "5.50"), (150, 300, "6.00")],
            "others": [("Fuel Surcharge", D(247) * D("0.37"))],
            "tax_rate": "0.05",
            "mstyle": ("", True, 2),
            "dstyle": "dd Mon yyyy",
            "L": {
                "consumer_number": "Account No.",
                "consumer_name": "Consumer Name",
                "service_address": "Address",
                "ps": "Billing Period Start",
                "pe": "Billing Period End",
                "bill_date": "Bill Date",
                "due_date": "Due Date",
                "units": "Units (kWh)",
                "prev": "Previous Reading",
                "curr": "Present Reading",
                "tariff": "Tariff Category",
                "fixed": "Fixed Charge",
                "energy": "Energy Charge",
                "taxes": "Electricity Duty",
                "total": "Net Payable",
                "bill_no": "Bill Number",
            },
            "lookalikes_extra": [],
        }
    )
)

# 05 WBSEDCL
SPECS.append(
    build(
        {
            "nn": "05",
            "slug": "wbsedcl",
            "fn": draw05,
            "board": "WBSEDCL",
            "state": "West Bengal",
            "board_addr": "Vidyut Bhavan, Bidhannagar, Kolkata - 700091",
            "gstin": None,
            "helpline": "90000 00074",
            "subdiv": "Bolpur Customer Care Centre",
            "bank_ac": "0000 3391 5502",
            "ifsc": "ZZZZ0000638",
            "consumer_no": "00123456789",
            "name": "Ashim Kumar Dutta",
            "addr": ["Ward No. 6, Sriniketan Road", "Bolpur, Birbhum", "West Bengal - 731204"],
            "pin": "731204",
            "meter": "ZZ2285601",
            "phone": None,
            "email": None,
            "ps": date(2026, 10, 9),
            "pe": date(2026, 11, 8),
            "bill_date": date(2026, 11, 14),
            "due": date(2026, 11, 29),
            "prev": 8875,
            "units": 134,
            "tariff": "Domestic (Rural)",
            "fixed": D("58.00"),
            "slabs": [(0, 100, "5.05"), (100, 150, "6.20")],
            "others": [
                ("Meter Rent", D("15.00")),
                ("Fuel and Power Purchase Cost", D(134) * D("0.18")),
            ],
            "tax_rate": "0.06",
            "mstyle": ("Rs. ", True, 2),
            "dstyle": "dd-Mon-yyyy",
            "L": {
                "consumer_number": "Consumer ID",
                "consumer_name": "Consumer Name",
                "service_address": "Address",
                "ps": "Bill Period From",
                "pe": "Bill Period To",
                "bill_date": "Date of Issue",
                "due_date": "Last Date of Payment",
                "units": "Consumption (kWh)",
                "prev": "Previous Reading",
                "curr": "Current Reading",
                "tariff": "Category",
                "fixed": "Fixed / Minimum Charge",
                "energy": "Energy Charge",
                "taxes": "Govt. Duty / Electricity Duty",
                "total": "Net Payable",
            },
            "lookalikes_extra": ["Bolpur Customer Care Centre"],
        }
    )
)

# 06 Tata Power-DDL
SPECS.append(
    build(
        {
            "nn": "06",
            "slug": "tata_power_ddl",
            "fn": draw06,
            "board": "Tata Power-DDL",
            "state": "Delhi",
            "board_addr": "NDPL House, Hudson Lines, Kingsway Camp, Delhi - 110009",
            "gstin": "07AABDT8642P1Z5",
            "helpline": "90000 00085",
            "bank_ac": "0000 1188 4472",
            "ifsc": "ZZZZ0000790",
            "consumer_no": "000234187",
            "name": "Shalini Bhandari",
            "addr": ["B-27, Pocket 4, Sector 11", "Rohini, Delhi - 110085"],
            "pin": "110085",
            "meter": "ZZ6150938",
            "phone": "90000 00023",
            "email": "shalini.bhandari@example.com",
            "ps": date(2026, 10, 3),
            "pe": date(2026, 11, 2),
            "bill_date": date(2026, 11, 5),
            "due": date(2026, 11, 20),
            "prev": 31620,
            "units": 367,
            "tariff": "Domestic (DS)",
            "fixed": D("120.00"),
            "slabs": [(0, 200, "3.00"), (200, 400, "4.50")],
            "others": [("PPAC", D(367) * D("0.31")), ("Pension Trust Surcharge", None)],
            "tax_rate": "0.05",
            "mstyle": (RUPEE, True, 2),
            "dstyle": "d Month yyyy",
            "L": {
                "consumer_number": "CA No.",
                "consumer_name": "Name",
                "service_address": "Supply Address",
                "ps": "Billing Period",
                "pe": "Billing Period",
                "period_label": "Billing Period",
                "bill_date": "Bill Date",
                "due_date": "Due Date",
                "units": "Units Consumed",
                "prev": "Previous Reading",
                "curr": "Current Reading",
                "tariff": "Tariff Category",
                "fixed": "Fixed Charges",
                "energy": "Energy Charges",
                "taxes": "Electricity Tax",
                "total": "Amount Payable by Due Date",
            },
            "lookalikes_extra": [],
        }
    )
)

# 07 APSPDCL
SPECS.append(
    build(
        {
            "nn": "07",
            "slug": "apspdcl",
            "fn": draw07,
            "board": "APSPDCL",
            "state": "Andhra Pradesh",
            "board_addr": "Tiruchanur Road, Kesavayana Gunta, Tirupati - 517501",
            "gstin": None,
            "helpline": "90000 00096",
            "bank_ac": "0000 5520 9013",
            "ifsc": "ZZZZ0000255",
            "consumer_no": "0000-4471-2290",
            "name": "Chennupati Lakshmi Narayana",
            "addr": ["Door No. 19-4-112/B, Korlagunta", "Tirupati - 517501"],
            "pin": "517501",
            "meter": "ZZ8847350",
            "phone": None,
            "email": None,
            "ps": date(2026, 10, 12),
            "pe": date(2026, 11, 11),
            "bill_date": date(2026, 11, 16),
            "due": date(2026, 12, 1),
            "prev": 7340,
            "units": 214,
            "tariff": "LT-1 Domestic",
            "fixed": D("60"),
            "slabs": [(0, 100, "3"), (100, 200, "5"), (200, 300, "7")],
            "others": [("Customer Charges", D("30")), ("FPPCA", D("214"))],
            "tax": D("72"),
            "mstyle": (RUPEE, True, 0),
            "dstyle": "dd.mm.yyyy",
            "L": {
                "consumer_number": "Unique Service Connection No. (USCNO)",
                "consumer_name": "Name of Consumer",
                "service_address": "Service Address",
                "ps": "Billing Period From",
                "pe": "Billing Period To",
                "bill_date": "Bill Date",
                "due_date": "Due Date",
                "units": "Units Billed",
                "prev": "Opening Reading",
                "curr": "Closing Reading",
                "tariff": "Category",
                "fixed": "Fixed Charges",
                "energy": "Energy Charges",
                "taxes": "Electricity Duty",
                "total": "Total Payable",
            },
            "lookalikes_extra": [],
        }
    )
)

# 08 Torrent Power
SPECS.append(
    build(
        {
            "nn": "08",
            "slug": "torrent_power",
            "fn": draw08,
            "board": "Torrent Power",
            "state": "Gujarat",
            "board_addr": "Torrent House, Off Ashram Road, Ahmedabad - 380009, Gujarat",
            "gstin": "24AABDT2718R1Z4",
            "helpline": "90000 00107",
            "board_email": "care@torrentpower.example.com",
            "subdiv": "Satellite Zone Office",
            "bill_no": "0026-0911-45521",
            "bank_ac": "0000 6204 1177",
            "ifsc": "ZZZZ0000871",
            "consumer_no": "00098145203",
            "name": "Hiteshbhai Jayantilal Parmar",
            "addr": ["B-304, Madhav Residency", "Satellite Road", "Ahmedabad 380015"],
            "pin": "380015",
            "meter": "ZZ4012689",
            "phone": None,
            "email": "hitesh.parmar@example.com",
            "ps": date(2026, 10, 10),
            "pe": date(2026, 11, 9),
            "bill_date": date(2026, 11, 13),
            "due": date(2026, 11, 28),
            "prev": 15204,
            "units": 276,
            "tariff": "RGP (Residential)",
            "fixed": D("95.00"),
            "slabs": [(0, 50, "3.20"), (50, 200, "3.95"), (200, 250, "5.00"), (250, 400, "5.20")],
            "others": [("Fuel Surcharge (FPPPA)", D(276) * D("1.10"))],
            "tax_rate": "0.15",
            "mstyle": ("Rs ", True, 2),
            "dstyle": "dd-Mon-yy",
            "L": {
                "consumer_number": "Service No.",
                "consumer_name": "Customer Name",
                "service_address": "Installation Address",
                "ps": "Bill Period From",
                "pe": "Bill Period To",
                "bill_date": "Bill Date",
                "due_date": "Due Date",
                "units": "Units Consumed",
                "prev": "Previous Reading",
                "curr": "Current Reading",
                "tariff": "Tariff",
                "fixed": "Fixed Charges",
                "energy": "Energy Charges",
                "taxes": "Electricity Duty",
                "total": "Net Amount Payable",
            },
            "lookalikes_extra": ["Satellite Zone Office"],
        }
    )
)

# 09 CESC
SPECS.append(
    build(
        {
            "nn": "09",
            "slug": "cesc",
            "fn": draw09,
            "board": "CESC",
            "state": "West Bengal",
            "board_addr": "CESC House, Chowringhee Square, Kolkata - 700001",
            "gstin": "19AAADC1618S1Z2",
            "helpline": "90000 00118",
            "subdiv": "Rashbehari Customer Care Centre",
            "bank_ac": "0000 2250 8836",
            "ifsc": "ZZZZ0000934",
            "consumer_no": "0012 3456 7890",
            "name": "Anindya Sekhar Pal",
            "addr": ["Flat 2C, 41 Lake Road", "Kolkata - 700029"],
            "pin": "700029",
            "meter": "ZZ1196047",
            "phone": None,
            "email": None,
            "ps": date(2026, 10, 6),
            "pe": date(2026, 11, 5),
            "bill_date": date(2026, 11, 9),
            "due": date(2026, 11, 24),
            "prev": 90412,
            "units": 391,
            "tariff": "Domestic (Rate R)",
            "fixed": D("90.00"),
            "slabs": [(0, 100, "5.70"), (100, 200, "6.60"), (200, 300, "7.30"), (300, 500, "8.20")],
            "others": [
                ("Fuel and Power Purchase Cost Adjustment", D(391) * D("0.42")),
                ("Meter Rent", D("12.00")),
            ],
            "tax_rate": "0.06",
            "mstyle": ("", True, 2),
            "dstyle": "dd/mm/yyyy",
            "L": {
                "consumer_number": "Consumer Number",
                "consumer_name": "Consumer",
                "service_address": "Premises Address",
                "ps": "Bill Period Start",
                "pe": "Bill Period End",
                "bill_date": "Date of Bill",
                "due_date": "Pay By",
                "units": "Units Consumed",
                "prev": "Previous Reading",
                "curr": "Present Reading",
                "tariff": "Tariff / Rate",
                "fixed": "Fixed Charge",
                "energy": "Energy Charge",
                "taxes": "Electricity Duty",
                "total": "Total Payable",
            },
            "lookalikes_extra": ["Rashbehari Customer Care Centre"],
        }
    )
)

# 10 DHBVN
SPECS.append(
    build(
        {
            "nn": "10",
            "slug": "dhbvn",
            "fn": draw10,
            "board": "DHBVN",
            "state": "Haryana",
            "board_addr": "Vidyut Sadan, Plot C-16, Sector 6, Panchkula - 134109",
            "gstin": None,
            "helpline": "90000 00129",
            "subdiv": "Hisar City Sub-Division",
            "bill_no": "0000-2914-7781",
            "bank_ac": "0000 9017 3320",
            "ifsc": "ZZZZ0000156",
            "consumer_no": "0000 913562",
            "name": "Satbir Singh Dahiya",
            "addr": ["H. No. 1182, Sector 14", "Hisar, Haryana 125001"],
            "pin": "125001",
            "meter": "ZZ3365820",
            "phone": "90000 00039",
            "email": None,
            "ps": date(2026, 10, 18),
            "pe": date(2026, 11, 17),
            "bill_date": date(2026, 11, 20),
            "due": date(2026, 12, 4),
            "prev": 5207,
            "units": 183,
            "tariff": "Domestic Supply (DS)",
            "fixed": D("100.00"),
            "slabs": [(0, 50, "2.50"), (50, 150, "2.75"), (150, 250, "5.25")],
            "others": [
                ("Fuel Surcharge Adjustment (FSA)", D(183) * D("0.25")),
                ("Meter Rent", D("10.00")),
            ],
            "tax_rate": "0.15",
            "mstyle": ("", False, 2),
            "dstyle": "dd-mm-yyyy",
            "L": {
                "consumer_number": "Consumer Account No.",
                "consumer_name": "Name of Consumer",
                "service_address": "Address of Premises",
                "ps": "Bill Period From",
                "pe": "Bill Period To",
                "bill_date": "Bill Issue Date",
                "due_date": "Due Date",
                "units": "Units Consumed",
                "prev": "Previous Meter Reading",
                "curr": "Current Meter Reading",
                "tariff": "Category",
                "fixed": "Fixed Charges",
                "energy": "Energy Charges",
                "taxes": "Electricity Duty",
                "total": "Total Amount Payable",
                "bill_no": "Bill No.",
            },
            "lookalikes_extra": ["Hisar City Sub-Division"],
        }
    )
)


def late_total(s, pct):
    s["late_total"] = q2(s["calc"]["total"] * (1 + D(pct)))


late_total(SPECS[5], "0.015")
late_total(SPECS[9], "0.02")


# ---------------------------------------------------------------- truth + render
def fields_of(s):
    cl = s["calc"]
    assert s["curr"] - s["prev"] == s["units"]
    assert cl["total"] == cl["fixed"] + cl["energy"] + cl["tax"] + sum(a for _, a in cl["others"])
    assert cl["energy"] == sum(r["amt"] for r in cl["slabs"])
    return {
        "board_name": s["board"],
        "state": s["state"],
        "consumer_number": s["consumer_no"],
        "consumer_name": s["name"],
        "service_address": ", ".join(s["addr"]),
        "billing_period_start": s["ps"].isoformat(),
        "billing_period_end": s["pe"].isoformat(),
        "bill_date": s["bill_date"].isoformat(),
        "due_date": s["due"].isoformat(),
        "units_consumed": s["units"],
        "previous_reading": s["prev"],
        "current_reading": s["curr"],
        "tariff_category": s["tariff"],
        "fixed_charges": float(cl["fixed"]),
        "energy_charges": float(cl["energy"]),
        "taxes": float(cl["tax"]),
        "total_amount": float(cl["total"]),
    }


def truth_of(s):
    pii = [
        ["PERSON", s["name"]],
        ["ADDRESS", ", ".join(s["addr"])],
        ["PINCODE", s["pin"]],
        ["CONSUMER_NO", s["consumer_no"]],
        ["METER_NO", s["meter"]],
    ]
    if s.get("phone"):
        pii.append(["PHONE", s["phone"]])
    if s.get("email"):
        pii.append(["EMAIL", s["email"]])
    look = []
    for k in ("helpline", "gstin", "bill_no", "ifsc", "bank_ac", "board_email", "board_addr"):
        if s.get(k):
            look.append(s[k])
    look += s.get("lookalikes_extra", [])
    return {"doc_type": "EB_BILL", "fields": fields_of(s), "pii": pii, "lookalikes": look}


def main():
    for s in SPECS:
        base = f"{s['nn']}_{s['slug']}"
        p = Page(os.path.join(HERE, base + ".pdf"))
        s["fn"](s, p)
        p.save()
        with open(os.path.join(HERE, base + ".truth.json"), "w") as fh:
            json.dump(truth_of(s), fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        print("wrote", base)


if __name__ == "__main__":
    main()
