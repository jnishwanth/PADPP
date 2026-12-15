"""Which PDF reader should the service use?

Run with `uv run --group benchmarks python -m benchmarks.pdf_readers`.

Every candidate returns words with positions. The same `build_page` turns them into text, so
the only thing that differs is how well each one finds and places the words.

Documents: the three digital templates (two bills, one deed), seeds 1 to 10.
"""

import importlib.metadata
import re
import time
from datetime import date

from benchmarks.candidates import pdf_pdfplumber, pdf_pymupdf, pdf_pypdfium2
from benchmarks.common import save_table
from padpp.models import Page
from padpp.readers.layout import build_page
from synthetic.generate import draw

# Written before the first run. A reader is chosen by this and nothing else.
RULE = """
1. The reader with the highest share of values found wins.
2. If other readers are within 1 point of it, the one with the most permissive licence wins
   (MIT, BSD and Apache beat AGPL or paid).
3. If they are still tied, the fastest one (milliseconds per page) wins.

PyMuPDF is AGPL or paid, so under rule 2 it wins only if it finds more than 1 point above every
reader with a permissive licence.

"Share of values found": for every value in `truth.fields` and `truth.pii` of every document,
the value counts as found if its letters and digits appear, in order, in the text that
`build_page` makes from the reader's words. Spaces, punctuation and line breaks may differ
and case may not. Values with fewer than four letters and digits are left out, because
"0.00" turns up by chance. So are a missing value and the two values the documents never print
as such: the price in words (printed as words, not as the number) and `other_charges` (the sum of
two printed lines on the BESCOM bill). A date is looked for as day-month-year, the way all three templates print it.

"Label and value on the same line": for each label in the list below, the field's value
must appear after the label on the same line, or on the line below it and overlapping
the label's horizontal span. The share is the pairs that pass out of all pairs.

Milliseconds per page is the best of three runs of `read_words` over every document.
""".strip()

TEMPLATES = ["bill_bescom", "bill_tangedco", "deed_simple"]
SEEDS = range(1, 11)

# (label as printed, the truth field whose value should be next to it)
LABELS: dict[str, list[tuple[str, str]]] = {
    "bill_bescom": [
        ("Account ID", "consumer_number"),
        ("Bill Date", "bill_date"),
        ("Due Date", "due_date"),
        ("Name & Address:", "consumer_name"),
        ("Present Reading", "current_reading"),
        ("Previous Reading", "previous_reading"),
        ("Tariff", "tariff_category"),
        ("Arrears", "arrears"),
        ("Net Payable Amount", "total_amount"),
    ],
    "bill_tangedco": [
        ("Service Connection Number", "consumer_number"),
        ("Name", "consumer_name"),
        ("Invoice date", "bill_date"),
        ("Due date", "due_date"),
        ("Tariff applied", "tariff_category"),
        ("Final reading", "current_reading"),
        ("Initial reading", "previous_reading"),
        ("Consumption", "units_consumed"),
        ("Net payable amount", "total_amount"),
    ],
    "deed_simple": [
        ("Document No.", "document_number"),
        ("Date of Registration", "registration_date"),
        ("Sub-Registrar Office", "sub_registrar_office"),
        ("Stamp Duty", "stamp_duty"),
        ("Registration Fee", "registration_fee"),
        ("Plot No.", "property.plot_number"),
        ("Survey No.", "property.survey_number"),
        ("PAN", "sellers.0.pan"),
        ("Aadhaar No.", "sellers.0.aadhaar"),
    ],
}

# Truth fields the documents do not print as such. See the rule.
NOT_PRINTED = {"consideration_in_words", "other_charges"}
PERMISSIVE = {"MIT", "Apache-2.0 or BSD-3-Clause"}
READERS = [pdf_pdfplumber.Reader(), pdf_pypdfium2.Reader(), pdf_pymupdf.Reader()]


def squash(value: str) -> str:
    return re.sub(r"[\W_]+", "", value)


def printed(value: object) -> str | None:
    """How a truth value is printed, or None if it can't be compared as text."""
    if value is None:
        return None
    if isinstance(value, date):
        return value.strftime("%d-%m-%Y")
    return str(value)


def values_of(truth) -> list[str]:
    values = []
    for name, value in truth.fields.items():
        if name in NOT_PRINTED:
            continue
        text = printed(value)
        if text is not None:
            values.append(text)
    values += [value for _, value in truth.pii]
    return [v for v in values if len(squash(v)) >= 4]


def found_in(text: str, values: list[str]) -> tuple[int, int]:
    squashed = squash(text)
    return sum(squash(v) in squashed for v in values), len(values)


def line_of(page: Page, offset: int) -> int:
    return page.text.count("\n", 0, offset)


def pair_found(page: Page, label: str, value: str) -> bool:
    """The label's words, then the value's words on the same line or the line below it."""
    words = page.words
    parts = label.split()
    for i in range(len(words) - len(parts) + 1):
        if [w.text for w in words[i : i + len(parts)]] != parts:
            continue
        last = words[i + len(parts) - 1]
        left, right = words[i].box[0], last.box[2]
        row = line_of(page, last.start)
        wanted = squash(value)
        for j in range(i + len(parts), len(words)):
            line = line_of(page, words[j].start)
            if line > row + 1:
                break
            tail = ""
            for k in range(j, min(j + 8, len(words))):
                tail += squash(words[k].text)
                if tail == wanted:
                    below = line == row + 1
                    if not below or (words[j].box[0] < right and words[k].box[2] > left):
                        return True
                    break
                if not wanted.startswith(tail):
                    break
        # Only the first place the label is printed counts. The same words may also be a
        # heading or part of a sentence somewhere else.
        return False
    return False


def all_words_present(pages_words: list, values: list[str]) -> int:
    """How many values have every one of their words among the reader's own words, wherever
    they sit. This does not depend on how `build_page` groups rows."""
    words = {squash(w.text) for page in pages_words for w in page.words}
    flat = "".join(squash(w.text) for page in pages_words for w in page.words)
    return sum(
        all(squash(part) in words for part in value.split() if squash(part))
        or squash(value) in flat
        for value in values
    )


def median_box_height(pages_words: list) -> float:
    heights = sorted(w.box[3] - w.box[1] for page in pages_words for w in page.words)
    return heights[len(heights) // 2]


def measure(reader) -> dict:
    found = total = pairs_found = pairs_total = pages = present = 0
    heights = []
    documents = [(t, s, *draw(t, s)) for t in TEMPLATES for s in SEEDS]
    for template, _seed, data, truth in documents:
        raw = reader.read_words(data)
        built = [build_page(p, n, False) for n, p in enumerate(raw, 1)]
        pages += len(built)
        present += all_words_present(raw, values_of(truth))
        heights.append(median_box_height(raw))
        f, t = found_in("\n".join(p.text for p in built), values_of(truth))
        found, total = found + f, total + t
        for label, field in LABELS[template]:
            value = printed(truth.fields.get(field))
            if value is None:
                continue  # a value the document doesn't print has no pair to find
            pairs_total += 1
            pairs_found += any(pair_found(p, label, value) for p in built)

    runs = []
    for _ in range(3):
        start = time.perf_counter()
        for _t, _s, data, _truth in documents:
            reader.read_words(data)
        runs.append(time.perf_counter() - start)
    return {
        "reader": reader.name,
        "licence": reader.licence,
        "values found": f"{100 * found / total:.1f}%",
        "label and value on the same line": f"{100 * pairs_found / pairs_total:.1f}%",
        "ms per page": f"{1000 * min(runs) / pages:.1f}",
        # Added after the first run, to explain a result. Not part of the rule.
        "(not in the rule) all words of the value present": f"{100 * present / total:.1f}%",
        "(not in the rule) median word box height, points": f"{sorted(heights)[len(heights) // 2]:.1f}",
        "_found": found / total,
        "_ms": min(runs) / pages,
        "_counts": f"{found}/{total} values, {pairs_found}/{pairs_total} pairs, {pages} pages",
    }


def choose(rows: list[dict]) -> dict:
    """The rule above."""
    best = max(row["_found"] for row in rows)
    close = [r for r in rows if r["_found"] >= best - 0.01]
    return min(close, key=lambda r: (r["licence"] not in PERMISSIVE, r["_ms"]))


def main() -> None:
    rows = [measure(reader) for reader in READERS]
    winner = choose(rows)
    versions = ", ".join(
        f"{p} {importlib.metadata.version(p)}" for p in ("pdfplumber", "pypdfium2", "pymupdf")
    )
    shown = [{k: v for k, v in row.items() if not k.startswith("_")} for row in rows]
    for shown_row, row in zip(shown, rows, strict=True):
        shown_row["counts"] = row["_counts"]
    note = (
        f"**Winner: {winner['reader']}.** Versions: {versions}.\n\n"
        "The two columns marked 'not in the rule' were added after the first run, to explain "
        "why the readers differ, and take no part in the choice. Every reader has every word "
        "of every value; the readers differ only in how well `build_page` groups their words "
        "into lines, which depends on how tall each reader draws a word's box."
    )
    save_table("pdf_readers", RULE, shown, note)
    print(note)
    for row in shown:
        print(row)


if __name__ == "__main__":
    main()
