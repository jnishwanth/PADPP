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
