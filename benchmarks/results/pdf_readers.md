# pdf_readers

Run on 2026-12-15. Machine: macOS-27.2.1-arm64-arm-64bit-Mach-O, arm64, Python 3.13.14.

**Rule, written before the run**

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

| reader | licence | values found | label and value on the same line | ms per page | (not in the rule) all words of the value present | (not in the rule) median word box height, points | counts |
|---|---|---|---|---|---|---|---|
| pdfplumber | MIT | 97.4% | 98.9% | 13.1 | 100.0% | 9.0 | 987/1013 values, 267/270 pairs, 50 pages |
| pypdfium2 | Apache-2.0 or BSD-3-Clause | 96.1% | 98.9% | 2.9 | 100.0% | 12.2 | 973/1013 values, 267/270 pairs, 50 pages |
| PyMuPDF | AGPL-3.0 or paid | 96.1% | 98.9% | 2.5 | 100.0% | 12.3 | 973/1013 values, 267/270 pairs, 50 pages |

**Winner: pdfplumber.** Versions: pdfplumber 0.11.11, pypdfium2 5.15.2, pymupdf 2.2.

The two columns marked 'not in the rule' were added after the first run, to explain why the readers differ, and take no part in the choice. Every reader has every word of every value; the readers differ only in how well `build_page` groups their words into lines, which depends on how tall each reader draws a word's box.
