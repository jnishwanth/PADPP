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
