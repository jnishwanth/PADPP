"""Which OCR engine should the service use to read scans?

Run with `uv run --group benchmarks python -m benchmarks.ocr_engines`.

OCR (optical character recognition) turns a picture of a page into words. Every candidate
returns words with positions and a confidence. The same `build_page` turns them into text, so
the only thing that differs is how well each one reads.

Documents: every template that prints a page (both bills, the TANGEDCO bill, the three deeds and
the notice), seeds 1 to 5, each scanned at the levels `scan` and `bad` from `synthetic/scans.py`.
Every page is read twice: as it is, and after `straighten` (image clean-up).
All the documents are made up. No real document is used.
"""

import importlib.metadata
import os
import time
import zlib
from difflib import SequenceMatcher

import numpy as np
import pymupdf
import pypdfium2

from benchmarks.candidates import ocr_doctr, ocr_rapidocr, ocr_tesseract
from benchmarks.common import save_table
from benchmarks.pdf_readers import found_in, values_of
from padpp.readers.image_prep import straighten
from padpp.readers.layout import build_page
from synthetic import scans
from synthetic.generate import draw

RULE = """
1. A candidate that cannot be run on the benchmark machine is not ranked. Its row says why
   ("not run: needs a system install"), and it stays a candidate for a re-run. A candidate that
   gives no position for a word is out, because the blacking-out of images and the layout rules
   need positions. A candidate that must download its models when it reads is out too, because
   the service loads models only from a local folder.
2. Among the ranked candidates, the one that reads the highest share of values wins.
3. If other candidates are within 2 points of it, the one that needs no system install wins
   (a system install means software outside Python packages, such as a program put on the
   machine with brew or apt).
4. If they are still tied, the one that supports more of Tamil, Telugu, Kannada, Hindi and
   Marathi wins. "Supports" is measured: a short line of each language (generic words, such as
   "electricity bill", in a font installed on the machine) is drawn and read, and it counts if at
   least 80% of the letters come back. A language is a measured fail if the engine has no model
   for it. If no font for a language is installed, it is "not measured" and does not count.
5. If they are still tied, the faster one (seconds per page) wins.

"Share of values read": for every value in `truth.fields` and `truth.pii` of every document, the
value counts as read if its letters and digits appear, in order, in the text that `build_page`
makes from the engine's words. Spaces, punctuation and line breaks may differ, and case may not.
Values with fewer than four letters and digits are left out, because "0.00" turns up by chance.
So are a missing value and the two values the documents never print as such (the price in words
and `other_charges`), as in benchmarks/pdf_readers.py. The share is counted over the pages of
both levels together. The levels have the same documents, so each counts the same.

Each engine's score is the better of its two runs (raw or cleaned-up). Clean-up is switched on
for the winner only if it raises the share by at least 1 point. Otherwise it is off, because a
step that does not clearly help is a step that can go wrong.

Seconds per page is the best of two passes over the cleaned-up pages of the `scan` level, and
includes the clean-up. Loading the model is not counted.
""".strip()

# The scan level that `make` uses for the scanned bill, and the worst the maker has.
LEVELS = ("scan", "bad")
# Every template that prints a page. "bill_tangedco_scan" is the TANGEDCO bill again, so it is
# not listed twice. The spreadsheet has no page.
TEMPLATES = [
    "bill_bescom",
    "bill_tangedco",
    "deed_simple",
    "deed_multi_scan",
    "deed_injection",
    "notice_circular",
]
SEEDS = range(1, 6)
DPI = 300  # what the service renders a PDF page at

# Generic words for the language test: "electricity bill", "consumer number", "amount due". Each
# language is drawn in a font that macOS has installed, shaped by MuPDF (Pillow here has no
# shaping for these scripts, so its Tamil would come out wrong).
FONTS = "/System/Library/Fonts/Supplemental/"
SAMPLES = {
    "ta": (["மின் கட்டணம்", "நுகர்வோர் எண்", "செலுத்த வேண்டிய தொகை"], "Tamil Sangam MN.ttc"),
    "te": (["విద్యుత్ బిల్లు", "వినియోగదారు సంఖ్య", "చెల్లించవలసిన మొత్తం"], "Telugu Sangam MN.ttc"),
    "kn": (["ವಿದ್ಯುತ್ ಬಿಲ್", "ಗ್ರಾಹಕ ಸಂಖ್ಯೆ", "ಪಾವತಿಸಬೇಕಾದ ಮೊತ್ತ"], "Kannada Sangam MN.ttc"),
    "hi": (["बिजली का बिल", "उपभोक्ता संख्या", "देय राशि"], "DevanagariMT.ttc"),
    "mr": (["वीज बिल", "ग्राहक क्रमांक", "देय रक्कम"], "DevanagariMT.ttc"),
}
LANGUAGE_NAMES = {"ta": "Tamil", "te": "Telugu", "kn": "Kannada", "hi": "Hindi", "mr": "Marathi"}
LETTERS_BACK = 0.8

ENGINES = [ocr_rapidocr.Engine(), ocr_tesseract.Engine(), ocr_doctr.Engine()]


def pages_of(pdf: bytes) -> list[np.ndarray]:
    pages = []
    for page in pypdfium2.PdfDocument(pdf):
        image = page.render(scale=DPI / 72, grayscale=True).to_numpy()
        pages.append(image.reshape(image.shape[:2]))
    return pages


def documents() -> list[tuple[str, str, bytes, object]]:
    """(level, template, scanned PDF, truth) for every page set to be read."""
    found = []
    for template in TEMPLATES:
        for seed in SEEDS:
            pdf, truth = draw(template, seed)
            for level in LEVELS:
                # The same seeding as `make`, so each template is damaged its own way.
                damage_seed = zlib.crc32(f"{template} {seed}".encode())
                found.append((level, template, scans.scan(pdf, level, damage_seed), truth))
    return found


def read_text(engine, image: np.ndarray, clean_up: bool) -> tuple[str, bool]:
    """The text `build_page` makes of the engine's words, and whether every word has a box."""
    page = engine.read_words(straighten(image) if clean_up else image, "en")
    positioned = all(w.box[2] > w.box[0] and w.box[3] > w.box[1] for w in page.words)
    return build_page(page, 1, True).text, positioned


def measure_values(engine, docs) -> dict:
    """Values read, by level, with and without clean-up, and whether positions came back."""
    counts = {(clean, level): [0, 0] for clean in (False, True) for level in LEVELS}
    positioned = True
    for level, _template, pdf, truth in docs:
        pages = pages_of(pdf)
        for clean in (False, True):
            texts = []
            for image in pages:
                text, ok = read_text(engine, image, clean)
                texts.append(text)
                positioned = positioned and ok
            found, total = found_in("\n".join(texts), values_of(truth))
            counts[clean, level][0] += found
            counts[clean, level][1] += total
    return {"counts": counts, "positioned": positioned}


def measure_seconds(engine, docs) -> float:
    """Seconds per page over the `scan` pages, clean-up included: the best of two passes."""
    pages = [image for level, _t, pdf, _truth in docs if level == "scan" for image in pages_of(pdf)]
    runs = []
    for _ in range(2):
        start = time.perf_counter()
        for image in pages:
            engine.read_words(straighten(image), "en")
        runs.append(time.perf_counter() - start)
    return min(runs) / len(pages)


def draw_lines(lines: list[str], font: str) -> np.ndarray:
    """The lines on a white page, one under another, as a grey picture."""
    page = pymupdf.open().new_page(width=520, height=60 + 90 * len(lines))
    css = f"@font-face {{font-family: f; src: url('{font}');}} body {{font-family: f; font-size: 44px;}}"
    html = "<body>" + "<br>".join(lines) + "</body>"
    page.insert_htmlbox(
        pymupdf.Rect(10, 10, 510, page.rect.height - 10),
        html,
        css=css,
        archive=pymupdf.Archive(FONTS),
    )
    pixmap = page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width)


def letters_back(expected: str, got: str) -> float:
    """The share of the expected letters that were read, in order. Spaces do not count."""
    expected, got = "".join(expected.split()), "".join(got.split())
    match = SequenceMatcher(None, expected, got, autojunk=False)
    return sum(block.size for block in match.get_matching_blocks()) / len(expected)


def measure_languages(engine) -> dict[str, str]:
    """For each language: "yes", "no" with the share read, or "not measured"."""
    verdicts = {}
    for code, (lines, font_name) in SAMPLES.items():
        font = FONTS + font_name
        if not os.path.exists(font):
            verdicts[code] = "not measured: no font"
            continue
        if code not in engine.languages:
            verdicts[code] = "no: no model"
            continue
        page = engine.read_words(draw_lines(lines, font), code)
        got = "".join(w.text for w in page.words)
        share = letters_back("".join(lines), got)
        verdicts[code] = "yes" if share >= LETTERS_BACK else f"no: {100 * share:.0f}% read"
    return verdicts


def percent(counts: list[int]) -> float:
    return counts[0] / counts[1]


def run_engine(engine, docs) -> dict:
    reason = engine.available()
    row = {
        "engine": engine.name,
        "licence": engine.licence,
        "system install needed": "yes" if engine.needs_system_install else "no",
    }
    if reason:
        return row | {"result": reason, "_ranked": False}
    values = measure_values(engine, docs)
    counts = values["counts"]
    pooled = {
        clean: [sum(counts[clean, level][i] for level in LEVELS) for i in (0, 1)]
        for clean in (False, True)
    }
    clean_better = percent(pooled[True]) > percent(pooled[False])
    best = pooled[clean_better]
    verdicts = measure_languages(engine)
    seconds = measure_seconds(engine, docs)
    return row | {
        "values read, as is": f"{100 * percent(pooled[False]):.1f}%",
        "values read, cleaned up": f"{100 * percent(pooled[True]):.1f}%",
        "scan, better run": f"{100 * percent(counts[clean_better, 'scan']):.1f}%",
        "bad, better run": f"{100 * percent(counts[clean_better, 'bad']):.1f}%",
        "word positions": "yes" if values["positioned"] else "no",
        "seconds per page": f"{seconds:.2f}",
        **{LANGUAGE_NAMES[c]: v for c, v in verdicts.items()},
        "counts": f"{best[0]}/{best[1]} values, {len(docs)} documents",
        "_ranked": values["positioned"],
        "_value": percent(best),
        "_raw": percent(pooled[False]),
        "_clean": percent(pooled[True]),
        "_seconds": seconds,
        "_languages": sum(v == "yes" for v in verdicts.values()),
    }


def choose(rows: list[dict]) -> dict | None:
    """The rule above."""
    ranked = [r for r in rows if r["_ranked"]]
    if not ranked:
        return None
    best = max(r["_value"] for r in ranked)
    close = [r for r in ranked if r["_value"] >= best - 0.02]
    return min(
        close,
        key=lambda r: (r["system install needed"] == "yes", -r["_languages"], r["_seconds"]),
    )


def table_rows(rows: list[dict]) -> list[dict]:
    """The rows as shown: no private column, and a "-" where an engine that did not run has none."""
    shown = [{k: v for k, v in row.items() if not k.startswith("_")} for row in rows]
    heads = list(dict.fromkeys(k for row in shown for k in row if k != "result"))
    heads.append("result")
    return [{h: row.get(h, "-") for h in heads} for row in shown]


def main() -> None:
    print(f"started {time.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)
    docs = documents()
    rows = []
    for engine in ENGINES:
        print("running", engine.name, flush=True)
        rows.append(run_engine(engine, docs))
        print({k: v for k, v in rows[-1].items() if not k.startswith("_")}, flush=True)
    winner = choose(rows)
    clean_up = winner is not None and winner["_clean"] - winner["_raw"] >= 0.01
    versions = ", ".join(
        f"{p} {importlib.metadata.version(p)}"
        for p in ("rapidocr", "onnxruntime", "python-doctr", "torch", "pytesseract", "pymupdf")
    )
    note = (
        f"**Winner: {winner['engine'] if winner else 'none'}. "
        f"Image clean-up: {'on' if clean_up else 'off'}.** Versions: {versions}.\n\n"
        f"Pages: {len(TEMPLATES)} templates x {len(SEEDS)} seeds x {len(LEVELS)} levels, rendered "
        f"at {DPI} dpi. The 'values read' columns pool both levels.\n\n"
        "RapidOCR ran with the settings the service ships (benchmarks/candidates/ocr_rapidocr.py "
        "imports them from the service): no line classifier, the detector shown 2,000 dots, one "
        "line recognised at a time. docTR and Tesseract ran with their own defaults.\n\n"
        "Tesseract was not run: it needs a system install, and none was made. Its adapter runs "
        "when a `tesseract` program is found, and then it is ranked like the others.\n\n"
        "Languages are measured on three short generic lines each, in a macOS system font. The "
        "Indian-language models RapidOCR used here were downloaded for this test and are not "
        "the ones the service ships (English only).\n\n"
        "Nothing in this file or in the .json was edited by hand. Both are written by this "
        "program, and the full output of the run is in ocr_engines.raw.txt."
    )
    save_table("ocr_engines", RULE, table_rows(rows), note)
    print(note)


if __name__ == "__main__":
    main()
