# Page 3: One bill, end to end

This page grows as the milestone's tasks land. So far it has one section, written for Task 7: reading documents.

## Reading documents (Task 7)

### What it does

A person uploads a file. The service has to turn it into text before any rule can look at it. This step handles PDFs that were made on a computer ("digital" PDFs) and Word files. It gives back pages of text, and for every word, where it sat on the page.

If the file cannot be read, the service says why with a short code and nothing else: `unsupported_type`, `damaged_file`, `password_protected`, `too_many_pages`, `too_large` or `empty_document`. The code never holds a file name, a value or a library's own message, because any of those could contain a person's details.

### What a text layer is, and why a scan has none

A digital PDF stores its words as text, each with a position. That stored text is the **text layer**. Reading it is quick and exact: no guessing.

A scan is a photograph of paper, kept inside a PDF. It holds pixels, not letters, so there is no text layer. Reading it needs **OCR** (optical character recognition: software that reads letters out of a picture). That arrives in Task 15. Until then, a PDF page with fewer than 20 letters and digits (punctuation does not count, so a page of a rule line and a page number is still a scan) is marked `is_scan=True` with empty text, which means "still to be read by OCR".

A Word file has a text layer too, but no pages and no positions. Its words get an empty box. Text in DOCX text boxes, footnotes and content controls is not read yet.

### How words become lines

Every reader returns only words with a box each. One function, `build_page` in `src/padpp/readers/layout.py`, turns them into text. It is the same function for PDFs now and for OCR later, so the rules for bills and deeds behave the same either way.

1. Words whose middles are within half a line height share a line. Lines go top to bottom.
2. Within a line, words go left to right.
3. A normal gap becomes one space. A gap of three characters or more is a gap between columns, so it becomes at least three spaces, in proportion to its width. That keeps a value in the column of its heading.
4. A line that starts away from the left edge of the page starts with spaces, in proportion to the distance. So a heading over the right-hand column ("Reading Date Status") stays above its values, and the last line of an address in the right-hand box does not look as if it were in the left one.

Most of the Tamil Nadu bill's two boxes, the wide header row of the BESCOM bill and the meter table come out as lines with the label first and its value after it. The address is the exception: it wraps over several lines in a box with another column beside it, so a line of the other column can sit between two lines of the address (see below).

Each word keeps `start` and `end`, its place in the page text, so `page.text[word.start:word.end]` is that word. Later steps use this to hide a value and to black it out in a picture.

### Which PDF reader, and how it was chosen

Three libraries can read a PDF's words: pdfplumber, pypdfium2 and PyMuPDF. The rule for choosing was written into `benchmarks/pdf_readers.py` before it ran:

1. The highest share of values found wins.
2. Within 1 point, the more permissive licence wins.
3. Then the faster one.

PyMuPDF's licence is AGPL (or paid). That means a service built on it may have to publish its own source, so it would win only if clearly better.

Ten seeds of each of the two bills and the sale deed, 50 pages. Run on 15 Dec 2026, and run again after the indent fix with the same rule and the same numbers.

| Reader | Licence | Values found | Label and value on the same line | ms per page | All words of the value present (not in the rule) | Median word box height (not in the rule) |
|---|---|---|---|---|---|---|
| **pdfplumber** | MIT | **97.4%** | 98.9% | 13.1 | 100.0% | 9.0 pt |
| pypdfium2 | Apache-2.0 or BSD-3-Clause | 96.1% | 98.9% | 2.9 | 100.0% | 12.2 pt |
| PyMuPDF | AGPL-3.0 or paid | 96.1% | 98.9% | 2.5 | 100.0% | 12.3 pt |

pdfplumber wins on rule 1, by 1.3 points. But read the last two columns: that lead is not because pdfplumber reads more text. All three readers have every word of every value. pdfplumber draws each word's box about 9 points tall, the others about 12. `build_page` puts words on one line when their middles are within half a line height, so shorter boxes group the rows a little differently, and on the bills that happens to keep the lines of an address together more often. The rule was fixed before the run, so pdfplumber is still the default. It is a measure of the pair (reader, `build_page`), not of the reader alone, and under a measure that only asked whether the words are there, the three would tie. It is also the slowest, at 13 ms a page, which does not matter under a 30-page limit. Weak spots, as they are: every value missed (26 for pdfplumber, 40 for the other two) is a service address. An address on a bill wraps onto two or three lines inside a box that has another column beside it, so a line of that other column comes between the address's lines, and the address is not found as one run of text. The bill rules (Tasks 8 and 16) must join an address across lines. Three of the 270 label and value pairs fail for every reader: in the deed, a PAN printed at the end of a line of running text wraps, so its value is on the next line but not under its label.

The full table and rule are in `benchmarks/results/pdf_readers.md`.

The reader is named in `config/tools.yaml`. Changing it is one line plus a file in `src/padpp/readers/`.

### Limits

20 MB, 30 pages per file and 20,000 characters on any one PDF page, set in one place (`Limits` in `src/padpp/readers/document.py`) so settings can override them. The page limits are there because a PDF a few kilobytes long can hold a page that costs gigabytes to read: its text is compressed, and the same words can be drawn a million times on one spot. Before the full reader runs, `pdf_guard.py` makes three cheap checks, and a page that fails any of them is refused with `too_large`. They are: how much content the page has once decompressed (2 MB, measured a piece at a time, so a 400 MB string is never held in memory); how many objects it draws (5,000); and how many characters pdfium finds (20,000). The first two are needed because pdfium's character count ignores text drawn on top of other text and builds the whole text page before counting, while the reader we use (pdfminer) keeps every piece. A page with a filter the guard cannot measure cheaply counts as too large. A Word file is also refused if it unpacks to more than 100 MB, since a small zip can hide a huge file.

### The type comes from the content

Uploads have no trustworthy file name. `sniff` in `src/padpp/readers/sniff.py` looks at the first bytes: `%PDF-` for a PDF, a zip holding `word/document.xml` for Word, and so on. Spreadsheets (Task 17) and pictures (Task 15) are recognised but not yet read, so they give `unsupported_type`.

### Files to open first

1. `src/padpp/readers/layout.py`: words into lines.
2. `src/padpp/readers/document.py`: `read_document`, the limits and the error codes.
3. `benchmarks/pdf_readers.py`: the rule, then the measuring.
4. `tests/readers/`: the examples.

### How to try it

```
uv run pytest tests/readers -v
uv run --group benchmarks python -m benchmarks.pdf_readers
```

### What the panel might ask

- **Why not just take the text the PDF library gives?** Libraries order text differently, and some put a label and its value on different lines. We take words and positions and build the text ourselves, so every reader, and later OCR, gives the same layout.
- **Why pdfplumber and not the faster ones?** The rule said to maximise the values found. It found more. Speed would only matter at a much larger scale.
- **Is pdfplumber really better at reading?** No. All three find every word. The 1.3-point lead comes from how word boxes of different heights group into lines in `build_page`, so I report it as an artefact of that pair, and I kept the winner the frozen rule gave.
- **Why not PyMuPDF?** It was not better, and its licence is AGPL.
- **What stops an error from leaking a name?** Every library error is replaced by a code, with `from None` so the original is not chained, and tests check this.
- **What about a scanned PDF?** It is marked as a scan with empty text. OCR reads it in Task 15.
