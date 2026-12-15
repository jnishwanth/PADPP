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
| RapidOCR | Apache-2.0 | no | 90.6% | 98.1% | 98.7% | 97.6% | yes | 1.24 | yes | yes | no: 52% read | no: 52% read | no: 78% read | 2510/2558 values, 60 documents | - |
| Tesseract | Apache-2.0 | yes | - | - | - | - | - | - | - | - | - | - | - | - | not run: needs a system install |
| docTR | Apache-2.0 | no | 90.4% | 96.8% | 98.4% | 95.3% | yes | 2.21 | no: 0% read | no: 0% read | no: 0% read | no: 0% read | no: 0% read | 2477/2558 values, 60 documents | - |

**Winner: RapidOCR. Image clean-up: on.** Versions: rapidocr 3.10.1, onnxruntime 1.32.0, python-doctr 1.2.0, torch 2.15.0, pytesseract 0.3.13, pymupdf 2.2.

Pages: 6 templates x 5 seeds x 2 levels, rendered at 300 dpi. The 'values read' columns pool both levels.

**How the rule was applied.** RapidOCR read the most values (98.1% with clean-up). docTR was within 2 points (96.8%) and, like RapidOCR, needs no system install, so rule 4 decided: RapidOCR supports two of the five Indian languages measured (Tamil and Telugu), docTR none. Clean-up raised RapidOCR's share from 90.6% to 98.1%, far over the 1-point bar, so it is on.

**Tesseract was not run.** It needs a system install (`brew install tesseract tesseract-lang`), and installing system software needs the owner's OK, so it was not installed. Its adapter is in `benchmarks/candidates/ocr_tesseract.py` and runs when a `tesseract` program is found. The rule ranks a system install lower, but it can still win on values read: it was never measured, so it is not ranked. The design document's earlier trial gave Tesseract 85% on normal scans and 45% on bad ones. Those are not this benchmark's numbers.

**Languages.** Measured on three short generic lines each, drawn in a macOS system font. The Indian-language models are not the ones the service uses: RapidOCR downloaded them for this test (PP-OCRv5 for Tamil, Telugu and Devanagari, PP-OCRv4 for Kannada). The service ships the English model only, because nothing yet asks for another language. Hindi and Marathi read 52% and 78% of the letters, and Kannada came out as the wrong letters, so those three count as not supported. docTR's pre-trained models read Latin letters only, so its 0% is expected. Three lines is a small test.

**Weak numbers.** 2% of values were still not read (48 of 2,558). Seconds per page (1.24 for RapidOCR, 2.21 for docTR) include 300-dpi clean-up and are for one M-series Mac. Time per page in the earlier trial was 0.5 to 0.7 s without clean-up. The documents are made up by us, so this is enough to choose a tool and not to claim accuracy.

The table was written from the saved JSON after the run's own table-writing step crashed on the Tesseract row (its columns differ). The numbers are unchanged. `table_rows` in `benchmarks/ocr_engines.py` fixes that for the next run.
