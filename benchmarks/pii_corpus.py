"""The texts of the detector benchmark, where each personal value sits in them, and the score.

The texts are the fake documents of synthetic/, read the way the service reads a digital PDF.
All of it follows the rule in benchmarks/pii_detectors.py.
"""

import io
import random
import re
from dataclasses import dataclass, field

import openpyxl

from padpp.readers.layout import build_page
from padpp.readers.pdf_pdfplumber import Reader
from synthetic.generate import TEMPLATES, draw

SEEDS = range(1, 11)
NAMES, ADDRESSES = {"PERSON"}, {"ADDRESS"}
IDS = {
    "AADHAAR",
    "PAN",
    "GSTIN",
    "IFSC",
    "PHONE",
    "EMAIL",
    "PINCODE",
    "CONSUMER_NO",
    "METER_NO",
}
SCORED = NAMES | ADDRESSES | IDS
# A word is a run of letters and digits. Initials and "No" are too short to count.
WORD = re.compile(r"[^\W_]+")
MIN_LENGTH = 3
# How many words of another box may sit inside a value that is printed across two columns.
MAX_SKIP = 12


@dataclass
class Occurrence:
    """One place a personal value is printed: its kind and the span of each of its words."""

    kind: str
    spans: list[tuple[int, int]]

    @property
    def counted(self) -> list[tuple[int, int]]:
        long = [s for s in self.spans if s[1] - s[0] >= MIN_LENGTH]
        return long or self.spans


@dataclass
class Document:
    template: str
    seed: int
    noisy: bool
    text: str
    pages: int
    found: list[Occurrence] = field(default_factory=list)  # every place a value is printed
    unfound: int = 0  # scored values that are in no place of the text


def words_of(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(), m.start(), m.end()) for m in WORD.finditer(text)]


def locate(text_words: list[tuple[str, int, int]], value: str) -> list[list[tuple[int, int]]]:
    """Every place the words of the value are printed, in order, with up to MAX_SKIP words of
    something else between two of them."""
    wanted = WORD.findall(value)
    if not wanted:
        return []
    places, i = [], 0
    while i < len(text_words):
        if text_words[i][0] != wanted[0]:
            i += 1
            continue
        spans, at = [(text_words[i][1], text_words[i][2])], i
        for word in wanted[1:]:
            nxt = next(
                (
                    j
                    for j in range(at + 1, min(at + 2 + MAX_SKIP, len(text_words)))
                    if text_words[j][0] == word
                ),
                None,
            )
            if nxt is None:
                break
            spans.append((text_words[nxt][1], text_words[nxt][2]))
            at = nxt
        if len(spans) == len(wanted):
            places.append(spans)
            i = at + 1
        else:
            i += 1
    return places


def read_text(template: str, data: bytes) -> tuple[str, int]:
    """The text of the document, and its pages. A spreadsheet is its rows, tab-separated."""
    if template.startswith("table"):
        sheet = openpyxl.load_workbook(io.BytesIO(data)).active
        rows = [
            ["" if c is None else str(c) for c in row] for row in sheet.iter_rows(values_only=True)
        ]
        return "\n".join("\t".join(row) for row in rows), 1
    sheets = Reader(max_pages=50).read_words(data)
    pages = [build_page(words, n, False) for n, words in enumerate(sheets, 1)]
    return "\n\n".join(p.text for p in pages if p.text), len(pages)


# OCR reads these letters and digits for one another, and a space is often lost.
CONFUSIONS = {
    "O": "0",
    "0": "O",
    "l": "1",
    "1": "l",
    "I": "l",
    "S": "5",
    "5": "S",
    "B": "8",
    "8": "B",
    "e": "c",
    "a": "o",
    "m": "rn",
}
MISREAD, SPACE_LOST = 0.02, 0.04


def with_ocr_errors(text: str, rng: random.Random) -> tuple[str, list[tuple[int, int]]]:
    """The text with errors, and for each character of the original where it ended up: its start
    and end in the new text (equal for a character that was dropped)."""
    out, where = [], []
    for char in text:
        start = sum(map(len, out))
        if char == " " and rng.random() < SPACE_LOST:
            where.append((start, start))
            continue
        out.append(CONFUSIONS[char] if char in CONFUSIONS and rng.random() < MISREAD else char)
        where.append((start, start + len(out[-1])))
    return "".join(out), where


def build_documents() -> list[Document]:
    documents = []
    for template in TEMPLATES:
        for seed in SEEDS:
            data, truth = draw(template, seed)
            clean, pages = read_text(template, data)
            rng = random.Random(f"noise {template} {seed}")
            noisy, where = with_ocr_errors(clean, rng)
            clean_words = words_of(clean)
            # What is printed where, on the clean text, and then moved to the noisy one.
            places = [(kind, locate(clean_words, value)) for kind, value in truth.pii]
            for variant, text in ((False, clean), (True, noisy)):
                doc = Document(template, seed, variant, text, pages)
                for kind, found in places:
                    if kind in SCORED and not found:
                        doc.unfound += 1
                    for spans in found:
                        if variant:
                            spans = [(where[s][0], where[e - 1][1]) for s, e in spans]
                        doc.found.append(Occurrence(kind, spans))
                documents.append(doc)
    return documents


# ---- Scoring ----


@dataclass
class Score:
    values: dict[str, list[int]] = field(default_factory=dict)  # class -> [hidden, total]
    address_words: list[int] = field(default_factory=lambda: [0, 0])
    others: list[int] = field(default_factory=lambda: [0, 0])  # [hidden, total]

    def add(self, doc: Document, hidden: bytearray) -> None:
        for place in doc.found:
            if place.kind not in SCORED:
                continue
            group = (
                "names"
                if place.kind in NAMES
                else "addresses"
                if place.kind in ADDRESSES
                else "ids"
            )
            ok = all(all(hidden[s:e]) for s, e in place.counted)
            tally = self.values.setdefault(group, [0, 0])
            tally[0] += ok
            tally[1] += 1
            if place.kind in ADDRESSES:
                self.address_words[0] += sum(all(hidden[s:e]) for s, e in place.counted)
                self.address_words[1] += len(place.counted)
        private = bytearray(len(doc.text))
        for place in doc.found:  # of every kind: a place name that is private is not "other"
            for s, e in place.spans:
                private[s:e] = b"\1" * (e - s)
        for _word, s, e in words_of(doc.text):
            if not any(private[s:e]):
                self.others[1] += 1
                self.others[0] += any(hidden[s:e])

    def missed(self) -> tuple[int, int]:
        total = sum(v[1] for v in self.values.values())
        return total - sum(v[0] for v in self.values.values()), total

    def share(self, group: str) -> float:
        hidden, total = self.values.get(group, [0, 0])
        return hidden / total if total else 1.0
