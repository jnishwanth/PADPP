# ocr_engines

Run on 2026-12-15. Machine: macOS-27.2.1-arm64-arm-64bit-Mach-O, arm64, Python 3.13.14.

**Rule, written before the run**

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

| engine | licence | system install needed | values read, as is | values read, cleaned up | scan, better run | bad, better run | word positions | seconds per page | Tamil | Telugu | Kannada | Hindi | Marathi | counts | result |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RapidOCR | Apache-2.0 | no | 90.5% | 98.4% | 98.5% | 98.4% | yes | 0.66 | yes | yes | no: 57% read | yes | yes | 2518/2558 values, 60 documents | - |
| Tesseract | Apache-2.0 | yes | - | - | - | - | - | - | - | - | - | - | - | - | not run: needs a system install |
| docTR | Apache-2.0 | no | 90.4% | 96.8% | 98.4% | 95.3% | yes | 2.27 | no: 0% read | no: 0% read | no: 0% read | no: 0% read | no: 0% read | 2477/2558 values, 60 documents | - |

**Winner: RapidOCR. Image clean-up: on.** Versions: rapidocr 3.10.1, onnxruntime 1.32.0, python-doctr 1.2.0, torch 2.15.0, pytesseract 0.3.13, pymupdf 2.2.

Pages: 6 templates x 5 seeds x 2 levels, rendered at 300 dpi. The 'values read' columns pool both levels.

RapidOCR ran with the settings the service ships (benchmarks/candidates/ocr_rapidocr.py imports them from the service): no line classifier, the detector shown 2,000 dots, one line recognised at a time. docTR and Tesseract ran with their own defaults.

Tesseract was not run: it needs a system install, and none was made. Its adapter runs when a `tesseract` program is found, and then it is ranked like the others.

Languages are measured on three short generic lines each, in a macOS system font. The Indian-language models RapidOCR used here were downloaded for this test and are not the ones the service ships (English only).

Nothing in this file or in the .json was edited by hand. Both are written by this program, and the full output of the run is in ocr_engines.raw.txt.
