"""Which detectors should find names and addresses in the service?

Run with `uv run --group benchmarks python -m benchmarks.pii_detectors`.

Written before the first run. The rule below is the whole of how a winner is chosen. The code
that measures it is added after this file is committed, and the rule is not changed to suit a
result. If it turns out to be wrong, a later commit says so and why.

Candidates (each one also has our ID-shape rules, which every setup of the service has, so they
do not decide anything):
  1. spaCy only                 (en_core_web_lg: PERSON, GPE, LOC and FAC)
  2. GLiNER only                (knowledgator/gliner-pii-large-v1.0)
  3. Presidio with spaCy and GLiNER
  4. Chitragupta only           (LatentAILabs/chitragupta-pii-indic)
  5. GLiNER with Chitragupta
  6. All three: Presidio with spaCy and GLiNER, plus Chitragupta

Presidio only passes on what the detectors it holds find, and the service hides anything any
layer finds. So the Presidio rows are computed from the spans of the detectors they hold, and a
test in tests/privacy checks that the live Presidio engine hides the same characters.
"""

import importlib.metadata
import json
import multiprocessing
import os
import resource
import sys
import time
from pathlib import Path

from benchmarks.common import save_table
from benchmarks.pii_corpus import Score, build_documents
from padpp.values.ids import find_ids

RULE = """
Documents: all eight templates in synthetic/ (two bills, a scanned bill, three deeds, a
spreadsheet and a notice), seeds 1 to 10. Every document is used twice: as the text of the
document, and again with OCR-style errors added (letters misread as digits and the reverse, and
spaces lost). 160 texts. The text is the whole document in one piece, as the service will give
it to the detectors. The scanned bill and the scanned deed are read from the digital page they
were drawn from, because the OCR did not exist yet when this benchmark was written.

Every candidate sees the same text, cut in the same pieces (1,200 characters, each starting 800
after the last, line breaks turned into spaces), and the ID-shape rules run on top of it.

What must be hidden: every place a value of `truth.pii` is printed, if its kind is a name
(PERSON), an address (ADDRESS) or an ID (AADHAAR, PAN, GSTIN, IFSC, PHONE, EMAIL, PINCODE,
CONSUMER_NO, METER_NO). The other kinds (PLACE, SURVEY_NO, PLOT_NO, EXTENT, AMOUNT) are hidden in
the service from what the rules already read, not by a detector, so they are not scored.
A value that two documents print the same way counts once for each place. A printed value is
found in the text word by word (a word is a run of letters and digits), in order, across line
breaks and past words of another box on the same lines. Words with fewer than three letters or
digits (initials, "No") count neither way.

"Fully hidden": every word of the value is covered, letter for letter, by something the
candidate found, of any kind. "Missed" is a value that is not fully hidden.

"Other words wrongly hidden": the share of words of the text that belong to no value of
`truth.pii` (of any kind) and have at least one letter covered. The lookalikes (the board's own
IFSC, an invoice number, a document number) are other words: hiding one is over-hiding, not a
catch.

Winner:
1. The candidate with the fewest missed values wins.
2. If other candidates are within 1 point of its share of missed values, the one with the
   lowest share of other words wrongly hidden wins.
3. If several are within 0.5 point of that lowest share, the one with the least memory wins.

Memory is the peak memory of a fresh process that loads the candidate's detectors and reads
every text (the sum, for a candidate made of several). Seconds per page are reported and take no
part in the choice, nor do the shares per kind, the share of address words, or any figure measured
on the clean text alone.
""".strip()


# ---- Everything below was written after the rule above was committed ----

# Added below the rule, not in it. The rule is as it was on 2026-12-15 before the first run.
#
# 2026-12-15, fix round 1 (after review):
# - The spaCy candidate now reads the same pieces as every other candidate (1,200 characters,
#   800 apart, line breaks as spaces). The first run gave it the whole raw text, which the rule
#   does not allow.
# - The Chitragupta candidate now keeps every tag the model gives (card, bank account, UPI id,
#   date of birth, Aadhaar, phone, email, PAN and the rest), as the service does. The first run
#   kept only person, address and PIN code, which the rule does not say.
# - A piece over a model's limit (512 tokens for Chitragupta, 768 words for GLiNER) is cut again.
# - Two candidates were added at the owner's request after the first run: Presidio's own
#   predefined recognizers (credit card, email, phone, IBAN, IP, URL, Indian vehicle
#   registration, voter ID and passport) with GLiNER, and with spaCy and GLiNER. They are scored
#   by the unchanged rule.
# - The "C1 probes" column is not in the rule and takes no part in the choice.

CACHE = Path(__file__).parent / ".cache"
MODELS = Path(os.environ.get("PADPP_MODELS_FOLDER", Path(__file__).parents[1] / "models"))

# The detectors that are run on their own. Every candidate is some of these, plus the ID shapes.
SINGLE = ["spacy", "gliner", "chitragupta", "builtins"]
CANDIDATES = {
    "spaCy only": ["spacy"],
    "GLiNER only": ["gliner"],
    "Presidio with spaCy and GLiNER": ["spacy", "gliner"],
    "Chitragupta only": ["chitragupta"],
    "GLiNER with Chitragupta": ["gliner", "chitragupta"],
    "All three": ["spacy", "gliner", "chitragupta"],
    # Added after the first run, at the owner's request.
    "Presidio built-ins with spaCy and GLiNER": ["builtins", "spacy", "gliner"],
    "Presidio built-ins with GLiNER": ["builtins", "gliner"],
}
# What the first review found the finished finder leaving visible. Not part of the rule.
PROBES = [
    ("card", "Card 4111 1111 1111 1111 was charged on the bill.", "4111 1111 1111 1111"),
    ("bank account", "Bank account: 0000 2804 1134 with SBI, Salem.", "0000 2804 1134"),
    ("UPI id", "UPI id murugan.s@examplebank was used.", "murugan.s@examplebank"),
    ("date of birth", "Date of birth: 12-05-1980", "12-05-1980"),
]
NO_MODEL = "ID shapes alone (for reference, not a candidate)"


def run_detector(name: str, texts: list[str], queue) -> None:
    """In a process of its own, so that its peak memory is its own. Puts back the spans of
    every text, the seconds the reading took and the peak memory in MB."""
    if name == "spacy":
        from benchmarks.candidates.spacy_names import SpacyNames, load_spacy

        detector = SpacyNames(load_spacy(MODELS))
        find = lambda text: [(f.start, f.end) for f in detector.find(text, "en")]
    elif name == "gliner":
        from padpp.privacy.detectors.gliner_names import GlinerNames, load_gliner

        detector = GlinerNames(load_gliner(MODELS))
        find = lambda text: [(f.start, f.end) for f in detector.find(text, "en")]
    elif name == "builtins":
        from benchmarks.candidates.presidio_builtins import PresidioBuiltins

        detector = PresidioBuiltins()
        find = lambda text: [(f.start, f.end) for f in detector.find(text, "en")]
    else:
        from padpp.privacy.detectors.chitragupta_names import ChitraguptaNames, load_chitragupta

        detector = ChitraguptaNames(load_chitragupta(MODELS))
        find = lambda text: [(f.start, f.end) for f in detector.find(text, "en")]
    find("Warm up Ravi Kumar, Chennai.")  # the first call is slow in every library
    start = time.perf_counter()
    spans = [find(text) for text in texts]
    seconds = time.perf_counter() - start
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS counts bytes and Linux kilobytes.
    probes = [find(text) for _, text, _ in PROBES]
    queue.put((spans, seconds, peak / (1 if sys.platform == "darwin" else 1024) / 2**20, probes))


def spans_of(name: str, texts: list[str], fresh: bool) -> dict:
    """One detector over every text, from the cache if it is there."""
    CACHE.mkdir(exist_ok=True)
    path = CACHE / f"pii_{name}.json"
    # "v2": the detectors changed in fix round 1, so a cache from the first run is not used.
    key = [len(texts), sum(map(len, texts)), "v2"]
    if path.exists() and not fresh:
        cached = json.loads(path.read_text("utf-8"))
        if cached["key"] == key:
            return cached
    context = multiprocessing.get_context("spawn")
    queue = context.Queue()
    child = context.Process(target=run_detector, args=(name, texts, queue))
    child.start()
    spans, seconds, megabytes, probes = queue.get(timeout=7200)
    child.join()
    result = {
        "key": key,
        "spans": spans,
        "seconds": seconds,
        "megabytes": megabytes,
        "probes": probes,
    }
    path.write_text(json.dumps(result), "utf-8")
    return result


def probes_caught(runs: list[dict] | None) -> str:
    """Which of the probes (see PROBES) the candidate's detectors and the ID shapes hide whole."""
    caught = []
    for n, (name, text, value) in enumerate(PROBES):
        hidden = bytearray(len(text))
        for found in find_ids(text):
            hidden[found.start : found.end] = b"\1" * (found.end - found.start)
        for run in runs or []:
            for start, end in run["probes"][n]:
                hidden[start:end] = b"\1" * (end - start)
        at = text.index(value)
        if all(hidden[at : at + len(value)]):
            caught.append(name)
    return ", ".join(caught) or "none"


def measure(label: str, documents, ids, runs: list[dict] | None) -> dict:
    score, clean_score, no_table = Score(), Score(), Score()
    for n, doc in enumerate(documents):
        hidden = bytearray(len(doc.text))
        for start, end in ids[n]:
            hidden[start:end] = b"\1" * (end - start)
        for run in runs or []:
            for start, end in run["spans"][n]:
                hidden[start:end] = b"\1" * (end - start)
        score.add(doc, hidden)
        if not doc.noisy:
            clean_score.add(doc, hidden)
        if not doc.template.startswith("table"):
            no_table.add(doc, hidden)
    missed, total = score.missed()
    pages = sum(doc.pages for doc in documents)
    return {
        "candidate": label,
        "values missed": f"{missed} of {total} ({100 * missed / total:.1f}%)",
        "names hidden": f"{100 * score.share('names'):.1f}%",
        "addresses hidden": f"{100 * score.share('addresses'):.1f}%",
        "IDs hidden": f"{100 * score.share('ids'):.1f}%",
        "other words wrongly hidden": f"{100 * score.others[0] / score.others[1]:.2f}%",
        "seconds per page": f"{sum(r['seconds'] for r in runs or []) / pages:.2f}",
        "peak memory, MB": f"{sum(r['megabytes'] for r in runs or []):.0f}",
        "(not in the rule) address words hidden": f"{100 * score.address_words[0] / score.address_words[1]:.1f}%",
        "(not in the rule) C1 probes hidden by the detectors and ID shapes": probes_caught(runs),
        "(not in the rule) values missed, clean text only": (
            f"{100 * clean_score.missed()[0] / clean_score.missed()[1]:.1f}%"
        ),
        "(not in the rule) values missed, without the spreadsheet": (
            f"{100 * no_table.missed()[0] / no_table.missed()[1]:.1f}%"
        ),
        "_missed": missed / total,
        "_over": score.others[0] / score.others[1],
        "_memory": sum(r["megabytes"] for r in runs or []),
        "_counts": f"{total} values, {score.others[1]} other words",
    }


def choose(rows: list[dict]) -> dict:
    """The rule above."""
    best = min(row["_missed"] for row in rows)
    close = [r for r in rows if r["_missed"] <= best + 0.01]
    lowest = min(r["_over"] for r in close)
    tied = [r for r in close if r["_over"] <= lowest + 0.005]
    return min(tied, key=lambda r: r["_memory"])


def main(fresh: bool = False) -> None:
    documents = build_documents()
    texts = [doc.text for doc in documents]
    ids = [[(f.start, f.end) for f in find_ids(text)] for text in texts]
    runs = {name: spans_of(name, texts, fresh) for name in SINGLE}
    rows = [
        measure(label, documents, ids, [runs[n] for n in names])
        for label, names in CANDIDATES.items()
    ]
    reference = measure(NO_MODEL, documents, ids, None)
    winner = choose(rows)
    versions = ", ".join(
        f"{p} {importlib.metadata.version(p)}"
        for p in ("presidio-analyzer", "spacy", "gliner", "torch", "transformers")
    )
    unfound = sum(doc.unfound for doc in documents)
    shown = [{k: v for k, v in row.items() if not k.startswith("_")} for row in [*rows, reference]]
    note = (
        f"**Winner: {winner['candidate']}.** Versions: {versions}. Models: en_core_web_lg 3.8.0, "
        "knowledgator/gliner-pii-large-v1.0 at f847f54, LatentAILabs/chitragupta-pii-indic at "
        f"ad42bda. {len(documents)} texts. {rows[0]['_counts']}. {unfound} scored values were "
        "printed nowhere in the text (for example, split across two columns) and are in no total."
    )
    save_table("pii_detectors", RULE, shown, note)
    print(note)
    for row in shown:
        print(row)


if __name__ == "__main__":
    main(fresh="--fresh" in sys.argv)
