# Page 3: One bill, end to end

This page covers the third milestone. Its goal is to take one electricity bill all the way through: upload, read, hide the personal details, ask an LLM, give back clean JSON. Task 6 builds the first part: **safe storage**. It comes before anything is accepted, because nothing may ever be saved unprotected. Later tasks add to this page.

## What Task 6 does

- It makes the one database file (SQLite) and its tables.
- It locks each uploaded file with a key that belongs to that document alone.
- It gives each personal value in a document a **token**, such as `<PERSON_1>`, and keeps the real value in a **vault**, locked with the same key.
- It reads `config/redaction.yaml`, which says what an LLM and our output may see for each kind of value.

## Encryption in plain words

**Encryption** scrambles data with a **key**, a long random number. Without the key the scrambled data (the *ciphertext*) is useless. With it you get the data back. We use AES-256-GCM from the `cryptography` library. AES is the scrambling method; 256 is the key size in bits; GCM is a mode that also makes a **tag**, a short fingerprint of the ciphertext. If anyone changes even one byte, the tag no longer matches and opening fails. So GCM gives us secrecy and also a warning if someone tampers.

**Nonce.** A nonce is a number used once. Each time we lock something we make a fresh random 12-byte nonce and store it in front of the ciphertext. It is not secret. It must never repeat with the same key: if two messages share a key and a nonce, an attacker can combine them and learn about both, and can even forge messages. 12 random bytes make a repeat practically impossible, especially as each document has its own key and holds only a few items.

**Associated data.** This is extra text, here called `context`, that is mixed into the tag but not stored. We use things like `file:<document id>` or `vault:<document id>:<token>`. To open a blob you must give the same context. Suppose someone copies document A's sealed vault entry into document B's row. The key may even be the same, but the context differs, so opening fails. It protects against **moving** data, where the tag alone protects against **changing** it.

**One key per document.** A leaked key then opens one document, not all of them. It also makes erasure simple.

**The master key.** The document keys are themselves stored locked, with a master key that is never in the database. (Task 9 will read it from an environment variable. Until then the tests pass one in.) Stealing the database alone gives nothing readable.

**How deleting a key erases data.** The originals and vault entries are locked with the document key. Delete the key and they are still on disk, but nobody can ever unlock them. That is called *crypto-shredding*. Because even the locked key could sit in old database pages, we do two more things: SQLite's `secure_delete` setting overwrites deleted content with zeros, and `destroy` ends with a *checkpoint*. SQLite first writes changes into a side file called the write-ahead log; the checkpoint copies them into the main file and empties the log, so the old locked key is in neither. A checkpoint cannot finish while another connection is in the middle of reading, and we will not make everyone wait for it. So `destroy` waits half a second, and if it is still blocked it writes the wipe down in a table (`pending_wipes`). `finish_wipes()` tries again later. The key is already deleted at that point, so the data cannot be opened either way.

## Tokens: one person, one token

`TokenBook` hands out `<PERSON_1>`, `<PERSON_2>`, and so on, counting each kind separately.

For people, the same name parts in any order, ignoring case and punctuation, are the same person: "K. Murugan" and "MURUGAN K". A single letter is an **initial**. It may stand for a full word that starts with that letter, but under two rules:

1. **One direction only.** In one comparison, the initials of one name open into the full words of the other, never both ways round. Otherwise "S. Murugan" and "M. Senthil" would match (S for Senthil, M for Murugan), and so would a father and son in "S. Murugan, S/o M. Selvaraj".
2. **One full word in common.** At least one full word must be exactly the same on both sides. Names that share only initials never merge.

So "K. S. Balakrishnan", "Kumar Subramani Balakrishnan" and "Balakrishnan K S" are one person, but "A. Basavaraj" and "B. Anitha" are two. We never merge on a subset either: "Murugan" and "Murugan Selvaraj" can be two people. If a new spelling fits two people already in the book, it gets its own token. A wrong merge mixes two people up; an extra token costs nothing. One limit is known: "Murugan Selvaraj" and "Selvaraj Murugan" get one token, because the same parts in any order are one person. In Tamil naming they could be a father and a son.

Other kinds are compared by what they mean, and when unsure they differ:

- IDs (Aadhaar, PAN, consumer number, phone and so on) match when the characters are the same once spaces, dashes and case are removed.
- Amounts match on their number: "1,000.00" and "1000" are one amount, "10,000.0" is another.
- Survey numbers, plot numbers, extents, addresses and places keep the breaks between groups: "12/3" and "1/23" are different survey numbers, and "1.25 acres" is not "12.5 acres", and "2-10" (2 acres 10 guntas) is not "2.10". Only spacing, punctuation style and case are ignored.

## The vault

`Vault.save` puts each token's real value in the database, locked with the document's key. The token, the kind and the document id are readable (they are not secret); the value is not. **A full Aadhaar number is never stored**, only `XXXX-XXXX-1094`. This includes a 12-digit number that a detector labelled just NUMBER or CODE, because the vault does not trust a label. Two checks do this: the rules file says `vault: mask` for Aadhaar, and the code also refuses to store a full Aadhaar whatever the file says. Each has its own test. Saving a document again replaces its entries, so a later run that finds fewer values cannot leave the earlier run's values behind. The entry's kind is part of what the lock protects, so changing it in the database is noticed. PAN is stored in full, so a permitted person can restore it later; everyone else sees `XXXXX5678X`.

## The rules file

`config/redaction.yaml` lists every kind at every level (`PUBLIC` to `RESTRICTED`), with `llm` (what an LLM is given) and `output` (what we show), each `token`, `mask` or `remove`. If a kind or level is missing, the rule is `remove`. It never falls back to showing the value. A typo in the file stops the service from starting with a message that names the setting, not the text.

## Files to open first

1. `src/padpp/privacy/crypto.py`: `seal`, `unseal`, `KeyRing`.
2. `src/padpp/privacy/tokens.py`: the matching rules for names.
3. `src/padpp/privacy/vault.py` and `redaction.py`, then `config/redaction.yaml`.
4. `src/padpp/storage/db.py` and `files.py`.
5. `tests/privacy/` and `tests/storage/`.

## Try it

`uv run pytest tests/privacy tests/storage -v`. To see the lock work, run `uv run python -c "from padpp.privacy.crypto import seal, unseal; import os; k=os.urandom(32); b=seal(k,b'hi','doc1'); print(b); print(unseal(k,b,'doc1')); unseal(k,b,'doc2')"`. The last call fails with `InvalidTag`.

## What the panel might ask

- **Why AES-GCM and not just AES?** GCM detects tampering. Plain AES would hand back garbage without telling us.
- **What if the nonce repeats?** The attacker can learn the XOR of two messages and forge new ones. Random 12-byte nonces under a per-document key make this negligible.
- **Where is the master key?** It will be read from an environment variable (Task 9; the tests pass one in). If it is lost, every document key is unreadable. If it leaks together with the database, everything is readable. A real deployment would use a key service.
- **Is a deleted original really gone?** The file is removed, and without the key its bytes are noise. Deleting a file does not overwrite its disk blocks, which is why it is sealed in the first place.
- **Why not a library for names?** The rules are short and we must explain each line. The matcher is about 80 lines.
- **Can two different people get one token?** Only if their names have the same parts, or initials that fit. Two people with identical names in one document cannot be told apart by anything in the text.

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

20 MB, 30 pages per file and 20,000 characters on any one PDF page, set in one place (`Limits` in `src/padpp/readers/document.py`) so settings can override them. The page limits are there because a PDF a few kilobytes long can hold a page that costs gigabytes to read. Its text is compressed, so a few kilobytes can unpack to hundreds of megabytes. The same words can be drawn a million times on one spot. A "form" (a stored drawing that a page can draw again and again) can be drawn 4,000 times, or can draw other forms. Even a setting that moves each letter back onto the last one makes 1.9 million letters look like one.

**Why a size check alone cannot protect a PDF reader.** Each of those tricks needs its own check, and each check I added was got round by a cleverer file in the next review. A check can only guess what a file will cost by looking at it, and the file can be built so that it looks cheap and is not. So the checks (`pdf_guard.py`) are only a quick front door: the page count, what the page costs to draw once forms are counted each time they are drawn, how many objects it draws, how many characters it has. They turn away the obvious files early, with a clear code.

**What a process ceiling does.** What stops the rest is `sandbox.py`. It reads each PDF in a separate Python process, started fresh (`spawn`), which shares nothing with the service. The parent looks at the child's memory ten times a second, and watches the clock. If the child runs for more than 30 seconds, or holds more than 1 GB, the parent kills it and refuses the document with `too_large`. If the child dies some other way, the code is `damaged_file`. It does not matter what the file does inside the child, because nothing it does can get past the kill. The answer comes back through a pipe, and an error from a library is never sent back, only a code, because the library's message may quote the document.

It costs time: about 76 ms to start the child for each document, measured on this machine. A bill takes about 15 to 30 ms to read, so reading is now several times slower. For an upload service that is the price of being able to say a hostile file cannot bring the worker down. The limits (30 seconds, 1 GB) are in `Limits`, so settings can change them. The kill is checked every 0.1 seconds, so a child can pass the ceiling a little before it is stopped: in the tests, with a 400 MB ceiling, the child peaked at about 450 MB.

One thing for whoever starts the service: a spawned child imports the starting script again, so a script that reads documents needs `if __name__ == "__main__":` around its start, as any Python program that uses `multiprocessing` does. The `padpp` command is a function in a module, so it is fine.

A Word file is also refused if it unpacks to more than 100 MB, since a small zip can hide a huge file.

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
- **Why a separate process for every PDF?** Because I could not make a size check that no file could get round. The process is watched from outside and killed at a time and memory limit, so the guarantee does not depend on understanding the file. It costs about 76 ms a document.
- **Is pdfplumber really better at reading?** No. All three find every word. The 1.3-point lead comes from how word boxes of different heights group into lines in `build_page`, so I report it as an artefact of that pair, and I kept the winner the frozen rule gave.
- **Why not PyMuPDF?** It was not better, and its licence is AGPL.
- **What stops an error from leaking a name?** Every library error is replaced by a code, with `from None` so the original is not chained, and tests check this.
- **What about a scanned PDF?** It is marked as a scan with empty text. OCR reads it in Task 15.

## Reading an electricity bill (Task 8)

### What it does

Given the text and word boxes of a bill, the rules fill in twenty fields: board name, state, consumer number, name, address, the two dates of the billing period, bill date, due date, units, the two meter readings, tariff, the six money lines (fixed, energy, tax, other charges, subsidy, arrears) and the total. A field the bill does not print is `None`. No LLM is involved at this step. The rules say how sure they are of each value, and which ones failed a check. Later tasks use that to decide what to ask an LLM.

### How a label finds its value

A bill is a set of labels with values next to them: "Due Date 15-11-2026". `find_labelled` in `src/padpp/doctypes/labels.py` does the finding.

1. **Where a label counts.** A label is real only at the start of a *cell*: the start of a line, or after a gap of two spaces or more (the layout step of Task 7 leaves such a gap between columns). So `Tax` is found on the line "Tax 81.29" but not inside "Interest on Tax 0.00", and not in a sentence such as "pay by the due date". A label also must not run on into a longer word: `Tax` is not the start of `Taxes`.
2. **Case and spaces do not matter.** "ConsumerNo.6049318275" still matches "Consumer No", because a PDF reader sometimes drops spaces.
3. **The value is to the right, or below.** First the cells to the right on the same line are tried, in order. The first one the field accepts is the value. A cell is accepted by the field's own reader: an amount field takes only something that parses as an amount, so the description "104 kWh at Rs 5.80" between the label and the figure is skipped. If nothing on the line fits, the cell on the next line that stands under the label is used. That is how BESCOM prints its first row: the labels in one line and the values in the line below.
4. **"Less".** A line that starts with the word *Less* (the word is in `config/languages/en.yaml`, key `deduction_words`) is taken off. "Less: Govt subsidy 1,040.00" is stored as -1040.00, so that the sum of the lines works.

### Why board files exist

Most labels are common ("Due Date", "Net Payable Amount"). They sit in `config/languages/en.yaml`, under `labels: eb_bill:`. Each board also has things that are its own, and those sit in one file per board in `config/boards/`: `bescom.yaml` and `tangedco.yaml`. A file says:

- `board_name`, `state`, and `recognise`: phrases printed on the bill. The board with the most of its phrases found is the one.
- `labels`: extra labels for fields. A board's labels are tried before the common ones, and a longer label before a shorter one.
- `not_charged`: charges the board never prints (Tamil Nadu prints a dash for tax and has no arrears line). These stay empty, and they are not counted as missing, so no LLM is asked to invent them.
- `sums`: a field that is several lines added up. BESCOM has no "other charges" line, only a surcharge and a fuel adjustment.
- `name_and_address`: BESCOM prints "Name & Address:" and then the name and the address on the lines below, with no labels of their own.

A new board is one new file. There is no board name and no label in the Python. A test searches the code to make sure of that (`test_no_board_name_or_label_is_written_in_the_code`), and a second test adds a made-up board, "Demo Vidyut", with only a YAML file. A wrong file stops the load with a message that names only the file, never its content.

### Addresses that wrap

An address wraps over two or three lines, and in a box with another column beside it, words of that column can sit between its lines. Reading line by line would cut the address, or glue a stranger's words into it. So `src/padpp/doctypes/blocks.py` joins lines by where their words *stand*, not by their order:

- A line continues the address if its first word starts at the same left edge as the first line (or, for the Tamil Nadu box, whose text is set against the right edge, if it ends at the same right edge), and it sits directly below the last line joined. Words of other columns are stepped over.
- It stops at a gap bigger than half a line, and at the label of the next row ("Invoice No" in the Tamil Nadu box has a value on the same right edge, which looks like part of the address, so a line is refused when another cell starts between the label's column and its own).

The result is one value with single spaces, which must equal the truth exactly. This also matters for privacy: an address cut in two by another column may not be found whole by the detectors of Task 10.

### Layouts the generator never makes

Reading our two fake bills perfectly proves little, because we made them. A review tried other layouts and found wrong values, so `tests/doctypes/test_bill_layouts.py` now holds pages built from words in other shapes. The rules that came out of it:

- A dash on its own between a label and a value is a separator ("Fixed Charges - 300.00" is 300.00). A dash glued to the digits is a minus ("-1,020.89"). Reading "- 300.00" as -300.00 flipped every charge at once, and the sum still agreed, which is why this one mattered most.
- A cell that is a label of any field is never a value. Under a row of headings, "Bill Date" is not a name.
- A charge row can have a quantity and a rate before the amount ("2  150  300.00"). The amount is the last number of the run, and a box on the same row ("Balance as of ... 3,200.00") is not reached.
- A stacked address ends at the next label, and a line that begins with a digit or a comma is not a name.
- The gap allowed between two lines of an address follows the page's own line spacing. A Word file has no word boxes, so a wrapped address there cannot be joined: it is read as its first line, at confidence 0.7 and flagged for review.
- A missing folder of boards or languages is an error. `EbBill.from_config(folder)` reads both from the config folder the service is given.

The rule for all of it: a wrong value at high confidence is the worst result, and nothing is checked after it. A missing value is safe, because it is asked of the LLM.

### When a rule is not sure, it says so

Adding a rule for each odd layout never ends. So round 2 of the review added one principle. A rule that cannot tell, flags: the field keeps its best value, `needs_review` is set, and confidence is 0.5, below the 0.6 line at which the LLM is asked. So the field is a gap, the LLM sees it (cleaned), and a person sees the flag. The cases are: an address a label cut short, an address over the line limit (`max_address_lines` in a board file, default 4), a row with two amounts and nothing to say which is the charge, and a name beside a label that may be a heading. A minus sign with a space after it ("- 250.00") is read as a separator. A credit printed that way loses its sign, and the total check catches it only when there are other charges. That is a known limit.

### Checks: do the numbers agree?

`src/padpp/doctypes/eb_bill/checks.py`:

- units = current reading - previous reading (`units_mismatch`);
- total = fixed + energy + tax + other charges + subsidy (a negative number) + arrears, within 1.00, because both boards round the total to a whole rupee (`total_mismatch`);
- the due date is not before the bill date; the billing period does not run backwards.

A meter that goes backwards (it was replaced) is a warning, `meter_went_backwards`, not an error. A credit bill with a negative total gives a mismatch, not a crash.

### What confidence means

`src/padpp/confidence.py`. A value read from a PDF's own text starts at 0.95. From OCR it starts at 0.90 times the OCR engine's confidence for the words. An LLM's answer can never be above 0.7. When a check fails, the fields it names are multiplied by 0.55, so 0.95 becomes about 0.52. That is below 0.6 (`ASK_LLM`), which is the line below which a required field counts as a gap and an LLM is asked. Below 0.75 (`REVIEW`) a field is flagged for a person to look at. These are my numbers, not measured ones. They are chosen so that one failed check is enough to send a value for a second reading.

### Accuracy

Seeds 1 to 10, every field: BESCOM 200 of 200, Tamil Nadu 200 of 200. Seeds 11 to 100: 1,800 of 1,800 each. No check raises an issue on any of them. Caution: these are our own fake bills. The rules were written while looking at the same generator, so this shows they read the layout we know, not that they read any real bill. The held-out third board (see the design, section 12) is the honest test.

### Files to open first

1. `src/padpp/doctypes/eb_bill/handler.py`: `extract`, and how a field is read.
2. `src/padpp/doctypes/labels.py`: `find_labelled`.
3. `config/boards/` and the `labels:` part of `config/languages/en.yaml`.
4. `src/padpp/doctypes/blocks.py`: joining lines.
5. `src/padpp/doctypes/eb_bill/checks.py` and `src/padpp/confidence.py`.

### How to try it

```
uv run pytest tests/doctypes tests/test_confidence.py -v
```

### What the panel might ask

- **Why labels in YAML and not in code?** A new board must not need a programmer. The test with the made-up board shows it.
- **What if a bill has a label you have never seen?** The field is `None`, and it counts as a gap, so the LLM is asked, with only cleaned text.
- **Why can the total be 1.00 out?** Both boards pay in whole rupees and print a rounding line. Anything bigger is a real mismatch.
- **Why 0.55?** It is chosen so that one failed check always takes a value below the line at which the LLM is asked, whatever its starting confidence. It is not learned from data.
- **Why not take the address as the text under the label?** Because another column's words can fall in between. A rule that reads in order would put them in the address, or cut the address short.
- **Why is the board name a field?** It is useful in the result, and it is how `not_charged` is chosen.
- **Does a passing check prove a value is right?** No. It shows that numbers agree. Two wrong numbers can agree by chance.

## Running the service (Task 9)

Task 9 joins the pieces into a service you can start with one command and use with `curl`. The LLM is not part of it yet (Task 12 builds the gateway), so every field comes from the rules. It still hides the personal ones.

### What happens to an uploaded bill

```
upload -> check kind by content -> seal and save -> queue a job -> return an ID
                       (the API, at once)
worker: read -> classify -> rules -> check -> clean -> save result
```

1. **Upload.** The API looks inside the file to see what kind it is, never at its name. It makes a key for this document, seals the file with it and saves it. The file name is sealed inside, because a name can hold a person's name. It then queues a job and replies `202` with a `document_id`. The whole upload stays in memory (20 MB at most). A web framework would normally write a big upload to a temporary file on disk, so we raise its limit for that. The size is **counted as the bytes arrive**, and the upload is refused with `413` the moment the count passes 20 MB plus a small allowance for the multipart wrapping. We do not trust the `Content-Length` header: a client can claim a small one and send a big body. For the same reason a request that uses `Transfer-Encoding` (a body sent in chunks of unknown total size) is refused with `411`, and so is one with no `Content-Length`.
2. **Same file twice.** We keep a **fingerprint** of the file: an HMAC, which is a hash that needs a secret key, so nobody can guess a file from it. The same file again gets the same `document_id`.
3. **The worker** takes one job at a time. It reads the file (`readers/`), then `classify` counts keywords to decide the type, then the rules read the fields, then `check` tests that the numbers agree, then `clean` hides the personal fields. Each step is written to the **trace** with its time.
4. **Classify.** Each document type brings its own keywords with a weight each. The type with the best total wins, but only if the total is at least 6 and the winner has 1.5 times the runner-up's. Otherwise the answer is `UNKNOWN`, which gets the strictest level (RESTRICTED) and gets no rules at all.
5. **Clean.** A field with a `kind` (a name, an address, a consumer number) is swapped for a token such as `<PERSON_1>`, or masked, or removed, as `config/redaction.yaml` says for that kind and level. The real value goes in the vault, sealed with the document's own key. The saved result holds only tokens and masks. Each field also keeps a private note of its token, which is never sent to a viewer. Full text cleaning comes in Task 11.
6. **Result.** Dates are ISO text (`2026-06-18`), amounts are text with two decimals (`"878.00"`) so no digit is lost, and counts are numbers.

### Who may do what

The `X-API-Key` header holds a key. Three roles, each able to do what the one before can: `viewer` (upload, read), `privileged` (also `?rehydrate=true`, real values) and `admin`. A missing or wrong key is `401`, a key too weak is `403`. Every use of real values is written to the `access_log` table and logged. A refused one is not.

### When something fails

- A file we cannot read (damaged, password-protected, too large) fails **at once** with a code such as `damaged_file`. Trying again would give the same answer, so it is not queued again.
- A job that **crashes** (an error in a step; or the worker was killed, in which case the job is found again when the service is next started) is tried again after a wait (30 seconds, then 60), up to three tries. Then it fails with `processing_failed`.
- Each job has a **time limit** (`PADPP_JOB_SECONDS`, 300 by default). Over it the job fails with `timed_out`.
- An error reply is `{"error": "<code>"}` and nothing else. FastAPI's own reply to a bad request repeats what it was sent, so we replaced it.

### Logs

Every line is one JSON object on standard error. `log_event` accepts only the fields on a fixed list, and a value must be a number or a short code with no spaces. The protection is the fixed list: there is no field for a name, a file name, a value or a message, so there is nowhere to put one. The check on the value is a second net, not a guarantee. It refuses anything with a space (a sentence, an error message), but a single word, such as a surname or an ID written without spaces, would pass it. So the code that logs must pass only codes, our own IDs, type names and numbers, and the tests check what each caller writes. Errors log the step and the error's type only. Even a library's own warnings come out as JSON with no message.

### Try it for real

In an empty folder (here `~/try`), start the service. The first time it makes its own keys and keeps them in `.env`:

```
mkdir ~/try && cd ~/try
uv run --project /path/to/PADPP padpp
```

Leave it running (stop it with Ctrl-C: it stops quietly, and everything it prints is JSON). In a second terminal, in the same folder:

```
KEY=$(grep '^PADPP_VIEWER_KEY=' .env | cut -d= -f2)
PRIV=$(grep '^PADPP_PRIVILEGED_KEY=' .env | cut -d= -f2)

# Upload. You get an ID at once.
curl -s -X POST localhost:8080/documents -H "X-API-Key: $KEY" \
     -F "file=@/path/to/PADPP/samples/bill_bescom.pdf"
# {"document_id":"WCEj8LYqTtpg8NS5pw0NOQ","status":"queued"}

# A moment later, read it. Personal fields are tokens.
curl -s localhost:8080/documents/WCEj8LYqTtpg8NS5pw0NOQ -H "X-API-Key: $KEY"

# Real values need the privileged key. The viewer key gets 403.
curl -s "localhost:8080/documents/WCEj8LYqTtpg8NS5pw0NOQ?rehydrate=true" -H "X-API-Key: $PRIV"
```

What I saw on a real run with `samples/bill_bescom.pdf`:

- The first call gave `status: queued` and `202`. Half a second later `status: completed`, `document_type: EB_BILL`, `sensitivity_level: CONFIDENTIAL`.
- `consumer_name` was `<PERSON_1>`, `service_address` was `<ADDRESS_1>` and `consumer_number` was `<CONSUMER_NO_1>`. Dates, readings and amounts were shown as they are printed.
- The trace had five steps: read (235 ms for one page), classify, rules (20 fields found, none missing), check (no issues) and clean (3 tokens).
- With `?rehydrate=true` and the viewer key: `{"error":"forbidden"}`, status 403. With the privileged key: the real name, number and address.
- Uploading the same file again, under another name, gave the same ID and `200`.
- Standard output stayed empty. Standard error had only JSON lines, such as `{"at": "...", "level": "info", "event": "request", "method": "POST", "route": "/documents", "status_code": 202, "ms": 4, "role": "viewer"}`. The route is the pattern (`/documents/{document_id}`), never the real ID, and there is no name or number in any line.
- Started again in the same folder, it used the same `.env` and kept the data. With `.env` deleted but the data still there, it stopped with `{"level": "error", "event": "startup_failed", "error": "PADPP_MASTER_KEY"}` and exit code 2, because new keys could not open the old data.

### Files to open first

1. `src/padpp/cli.py`: `ensure_keys` (when `.env` is made) and `main` (the API and the worker).
2. `src/padpp/pipeline.py`: the five steps and `_clean`.
3. `src/padpp/worker.py`: `run_once`, the retry rule and the time limit.
4. `src/padpp/api/app.py`: the routes, the error replies and the request log. `src/padpp/api/uploads.py` for what an upload does.
5. `src/padpp/logs.py`: `log_event`.
6. `src/padpp/classify/classifier.py`.

### How to try the tests

```
uv run pytest tests/classify tests/test_pipeline.py tests/test_worker.py tests/api tests/test_logs.py tests/test_settings.py tests/test_cli.py tests/test_results.py -v
```

### What the panel might ask

- **Why not send the job straight to the worker?** The upload must answer at once, and a crash must not lose the job. The queue is a table in the database, so a job survives a restart.
- **What if the worker dies half way through a job?** The job stays "running" in the database, and nothing notices until the service is started again: on start the worker puts every job still "running" back in the queue (the try already counted stays counted, so three tries is still the most). While the service runs, a dead worker is not restarted and `/health` still says `ok`. That is a known gap, listed in the build log, and not part of this task.
- **Why two processes?** A slow or crashed job cannot stop the API from answering. The PDF reader is a third process inside the worker, with its own time and memory limit, so a hostile file cannot take the worker down.
- **How do you know no name gets into a log?** `log_event` has no field for one: it accepts only listed fields, and only numbers or short codes with no spaces (a second net: a single word would pass it). A test tries to log a name in a sentence and expects an error. The running service is also tested: it uploads a bill whose file name holds the customer's name and checks every line of both streams.
- **Why does the same file give the same ID?** So that a repeated upload is safe and costs nothing. The fingerprint uses a secret key, so someone with the database alone cannot test whether a given file is in it.
- **Is `UNKNOWN` really safe?** It gets level RESTRICTED, no rules read it and (from Task 12) no LLM will ever be sent it. When unsure, we block.
- **Why are keys made on first run only when there is no data?** New keys could not open data made with the old ones. In that case it stops and names the missing key, never its value.
- **What can the time limit not stop?** A single long call into a C library, since Python acts on the timer only between its own steps. The PDF read, the most likely, has its own limit in a child process. Other steps work on text that is already limited in size.
