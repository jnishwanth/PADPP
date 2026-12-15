# Privacy-aware document parser: design

**Status:** approved; tools in section 10 are starting picks, confirmed by a benchmark at each step · **Written:** 14 Dec 2026 · **Due:** 17 Dec 2026, afternoon

Items marked **(my call)** are choices made while writing this, not things you asked for. Change any of them.

## 1. What we're building and why

A service that takes in electricity bills, sale deeds, spreadsheets and public notices, and returns clean JSON. No personal data may reach an outside LLM, and the service must be able to prove it.

It's a take-home for EY. It succeeds if you can answer the brief's six walkthrough questions by pointing at something that works, and can explain every part.

**Goals**
- The whole path works: upload, process, read the result.
- Personal data is hidden before any LLM call, and a second check blocks anything that slipped through.
- Accuracy is measured, including where it's poor.
- It runs with one command, `uv run padpp`, with no API key needed.

**Not goals**
- Supporting every state board or every style of deed.
- User accounts or cloud deployment. DESIGN.md will describe these.
- Full regional language support. The code leaves room for it (section 13), and it's the first thing to add if time is left after the main bonuses.

**What would make this a failure, even if it runs**
- Personal data in a prompt, a log, an error message or a temp file on disk.
- Code you can't explain.
- Accuracy figures that only prove we can read our own templates.

## 2. Words used here

| Word | Meaning |
|---|---|
| **OCR** | Reading text out of a picture. We use RapidOCR. It also reports where each word is and how sure it is. |
| **NER** | A small local model that spots names and addresses in text. We use two: GLiNER PII, and spaCy as a second opinion. |
| **Presidio** | Microsoft's free toolkit for finding personal data. It runs all our detectors and combines what they find. |
| **Token** | A stand-in such as `<PERSON_1>`. The same person gets the same token throughout a document. |
| **Cleaning** | Swapping personal data for tokens. |
| **Vault** | The encrypted table that remembers which token stands for which value. |
| **Rehydrate** | Swapping tokens back to real values, for someone allowed to see them. |
| **Gateway** | The only part of the code allowed to talk to an LLM. |
| **Fail closed** | When unsure, block. |
| **Fingerprint** | A scrambled, one-way version of an ID. It lets us find matching documents without storing the ID. |

## 3. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Rules first, LLM only for the gaps | Cheap, works with no LLM, easiest to explain. Costs time writing rules. |
| B | Clean, then have an LLM extract everything | Least code, copes with new layouts. Every document depends on the cleaning being perfect, and it's weak without a model connected. |
| C | Local model only | Safest. The panel may not be able to run it, and it skips the external LLM controls the brief asks for. |

## 4. How a document moves through

```
                        RAW DATA AREA                         |   CLEANED DATA ONLY
                                                              |
upload -> encrypt -> read text -> classify -> run rules -> clean -> gateway -> LLM
          & queue    (OCR if a                               |  |               |
                      scan)                                  |  |               |
                                                   vault <---+  |               |
                                                              |                 |
result <- save (tokens only) <- check sums <- match up <------+---- answer -----+
```

1. **Upload.** The API checks file type by content, not by name. It encrypts the file, saves it, queues a job and returns a `document_id`.
2. **Read.** A worker picks up the job. Digital PDFs give text directly. A page with almost no text is treated as a scan: turned upright, straightened, then read by OCR.
3. **Classify.** Keyword scoring picks the type. A low score or near-tie gives `UNKNOWN`. Nothing leaves the machine.
4. **Run rules.** The rules for that type read the fields they know, and sums and dates are checked straight away. A failed check lowers confidence, so a misread bill can trigger step 6.
5. **Clean.** Detectors find personal data and swap it for tokens. Values the rules already found, such as the consumer's name, are hidden everywhere else too.
6. **Fill gaps.** If required fields are missing or doubtful, and the policy allows it, the gateway asks an LLM for those fields only.
7. **Check again.** If the LLM disagrees with a rule, its answer is used only if it makes the failed check pass. Otherwise we keep the rule's value and flag the field for review.
8. **Save.** The stored result contains tokens or masked values, never originals.

**Where raw data exists:** in the worker's memory while processing, in the encrypted original, and in the encrypted vault. Raw extracted text is never saved. Web frameworks often write large uploads to a temp file, so we keep uploads in memory (20 MB limit), and OCR also works from memory. A test checks that nothing is written outside the data folder. File names can contain a person's name, so they are encrypted and never logged.

## 5. Rules, in the order we build them

Most stable first. These tiers also decide where a rule lives: stable rules are code, changeable ones are config.

| Order | Rules | How often they change |
|---|---|---|
| 1 | **ID shapes:** Aadhaar, PAN, GSTIN, IFSC, phone, email, PIN code | Almost never |
| 2 | **Numbers and sums:** `₹12,34,567.00`, "Twelve Lakh Thirty-Four Thousand", dates, units = current − previous, total = sum of all charges including surcharges, subsidy and arrears, within 1.00 because real bills round the total to a whole rupee | Almost never |
| 3 | **Common labels:** "Consumer No", "Due Date", "Survey No", "S/o", "residing at" | Rarely |
| 4 | **Deed structure:** parties, schedule of property, boundaries, witnesses | Sometimes |
| 5 | **Board layouts:** one YAML file per electricity board | Often |
| 6 | **LLM:** whatever is left | No rule needed |

**Bills.** A shared file lists common labels for each field. A board's YAML file adds how to recognise that board and any labels unique to it. Supporting a new board means adding one YAML file.

**Deeds.** The text is split into sections first, then each section has its own small rules. Several sellers or buyers are handled as a list.

**Spreadsheets.** Read directly, never with an LLM. A column counts as personal data if its heading suggests it or its values match an ID shape. The result lists each column with its type and whether it's personal, plus the row count and the cleaned rows.

**Public notices.** Rules read the reference number, date and authority. The LLM writes the summary. Without an LLM, the summary is the first paragraph.

## 6. Protecting personal data

### Finding it
Presidio runs four layers on your machine, and we hide anything **any** of them finds:
1. **ID shapes** (tier 1), as our own patterns added to Presidio.
2. **Context**, such as a number after "Consumer No", a name after "S/o" or an address after "residing at".
3. **Names and addresses**, from GLiNER PII and spaCy. Long documents are fed to GLiNER in short overlapping pieces. Given a whole deed at once, it missed 15% of names and most of each address.
4. **Values the extraction rules already found** for sensitive fields.

The Aadhaar checksum only raises confidence. It never decides whether to hide a number. Presidio's built-in Aadhaar detector does: in our test it found 50 of 50 valid numbers, but 0 of 53 with a wrong checksum and 0 of 50 with one misread digit. We replace it with our own.

After the detectors, any remaining number of six or more digits that isn't a recognised date or bill amount becomes `<NUMBER_1>`. So does any code mixing letters with four or more digits. This is how we limit the damage from an ID format we've never seen.

If GLiNER can't be loaded, no LLM calls are allowed. The service still returns rule results.

### Hiding it
`config/redaction.yaml` sets, for each kind of data and sensitivity level, how it appears to an LLM and in our output: token, mask (`XXXX-XXXX-1234`) or removed.

- **Full Aadhaar numbers are never kept in the vault (my call).** Only the last four digits are, so even rehydrating shows `XXXX-XXXX-1234`. The encrypted original still has the full number until it expires.
- **The sale amount is treated as sensitive (my call).** The brief lists it as highly confidential in one table but doesn't lock it in another. We take the stricter reading. Stamp duty and registration fee are hidden too, because they are a fixed share of the price and would give it away.

### Storing it
Each document gets its own encryption key, which locks the original file and its vault entries. A master key from an environment variable locks those document keys. Deleting a document's key makes its data unreadable.

Originals are deleted after 24 hours and vault entries after 30 days **(my call, both configurable)**.

Fingerprints of PAN, phone, consumer number and Aadhaar are stored using a separate secret. They let an admin erase every document linked to a person, and could later link a bill to a deed. If that secret leaked, someone could guess IDs by brute force. Erasing a person also erases the whole document, including other people's details in it. DESIGN.md will cover both points.

## 7. The LLM gateway

**Policy** (`config/policy.yaml`):

| Level | Used for | LLM allowed |
|---|---|---|
| `PUBLIC` | Notices where no personal data was found | External, raw text |
| `INTERNAL` | Notices naming someone; spreadsheets with no personal data | External, cleaned text |
| `CONFIDENTIAL` | Bills; spreadsheets with personal data | External or local, cleaned text |
| `RESTRICTED` | Deeds, unknown types, anything containing an Aadhaar or PAN | Local only, cleaned text |

Finding more personal data can raise a document's level, never lower it. Spreadsheets and unknown types never call an LLM. Allowing external LLMs for deeds is a one-line change here.

**Every call goes through these steps:**
1. Check the policy.
2. Build the prompt from cleaned text, using only the sections needed for the missing fields.
3. **Scan the finished prompt** (below). Block if anything is found.
4. Call the LLM, with a time limit and up to three tries.
5. Check the reply fits the expected JSON shape.
6. **Check every answer appears in the text we sent.** Reject invented values and tokens. Notice summaries can't be checked this way, so they are scanned for personal data and marked as LLM-written.
7. Log the call: document ID, model, policy decision, prompt hash, token usage, time taken, outcome.

**The scan must not repeat the detectors**, or it would miss the same things. It checks for:
- any original value from this document, ignoring spaces, punctuation and capitals, including parts of names;
- looser ID shapes that allow for OCR mix-ups such as O and 0;
- any long number nobody has explained.

Text confirmed as public skips the first and third checks, since it has no hidden values and its reference numbers are expected.

**What still gets through:** a name that every detector missed. No check can catch that, which is why deeds stay local by default. We measure and report how often it happens.

**Hidden instructions in documents.** If text looks like an instruction to an AI, we skip the LLM, keep the rule results and flag the document. As further protection, the LLM has no tools, document text is clearly marked as data, and steps 5 and 6 reject odd answers. Anything in a document that looks like one of our tokens is neutralised before cleaning.

**Connecting a model.** One generic connector speaks the OpenAI API format, set by URL, model and key. That covers Splash, OpenAI, Ollama and vLLM. Each connection is marked `local` or `external`, and startup fails if a `local` one points to a public internet address.

**Default is a mock** that returns "not found" for every field, so the panel can run everything without a key. It never invents answers.

**If the LLM is down,** we return the rule results with a warning.

## 8. API

| Call | Who | Does |
|---|---|---|
| `POST /documents` | viewer | Upload. The same file twice returns the same ID, unless the first was erased or has expired. |
| `GET /documents/{id}` | viewer | Status and cleaned result |
| `GET /documents/{id}?rehydrate=true` | privileged | Real values. Every use is logged. |
| `DELETE /documents/{id}` | admin | Erase one document |
| `POST /erasure-requests` | admin | Erase everything linked to an ID |
| `GET /health`, `GET /metrics` | open | Health and counts |

Roles come from API keys set in environment variables.

```json
{
  "document_id": "…", "status": "completed",
  "document_type": "EB_BILL", "sensitivity_level": "CONFIDENTIAL",
  "extracted_fields": {
    "consumer_name":  {"value": "<PERSON_1>", "confidence": 0.94, "source": "deterministic", "needs_review": false},
    "units_consumed": {"value": 245, "confidence": 0.55, "source": "ocr_rule", "needs_review": true}
  },
  "warnings": [{"code": "units_mismatch", "fields": ["units_consumed"]}],
  "validation_errors": [],
  "processing_trace": [{"step": "llm", "used": true, "model": "mock", "policy": "confidential_cleaned_text", "outcome": "not_found"}]
}
```

Warnings use codes and field names, never the values themselves.

**Confidence** is a guide, not a probability. It starts from how the value was found, drops with poor OCR, and drops again if a check fails. LLM answers are capped at 0.7. Below 0.6 we ask the LLM; below 0.75 the field is flagged for review **(my call, adjusted after measuring)**.

## 9. File structure

```
src/padpp/
  api/          web routes and role checks
  worker.py     takes jobs from the queue
  pipeline.py   runs the steps in order and records the trace
  models.py     shared data shapes: Page, Word, Field, Finding, Result
  readers/      file -> text: pdf, image (OCR), docx, tables
  classify/     text -> type and sensitivity
  doctypes/     one folder per type: eb_bill, sale_deed, structured, public_notice
  values/       Indian numbers, amounts in words, dates
  privacy/      detectors, cleaning, vault, encryption, fingerprints
  gateway/      policy, scan, call log, connectors (mock, openai_compatible)
  storage/      database, encrypted files, expiry clean-up
config/         policy.yaml, redaction.yaml, boards/*.yaml
synthetic/      fake document generator, with the right answers
samples/        generated documents
evaluation/     accuracy of the finished system
benchmarks/     tool comparisons, with saved results
tests/
```

**Three rules that keep it modular**, each enforced by a test:
1. Only `gateway/` may import anything that makes web requests.
2. The gateway accepts only a `CleanText` object, and only `privacy/` can create one. Passing raw text is an error, not a mistake waiting to happen.
3. Document types don't know about the vault, the gateway or the API. They take text and return fields.

**Adding a document type,** such as a property tax receipt, means one new folder holding its keywords, fields, rules and checks, plus two lines: its name, and its entry in the list of types.

## 10. Tools

Every tool sits behind a small interface, so swapping one means adding a file and changing a line of config. The picks below are where we start. At the step where each tool is needed, a benchmark in the repo compares the candidates on our generated documents, and the winner becomes the default.

| Job | Interface | Starting pick | Also benchmarked | What decides it |
|---|---|---|---|---|
| Reading digital PDFs | `PdfReader` | pdfplumber | pypdfium2, PyMuPDF | Correct text order in tables, word positions, speed, licence |
| Reading scans | `OcrEngine` | RapidOCR (PaddleOCR's models) | Tesseract, docTR | Important values read correctly, word positions, speed, Indian languages, ease of install |
| Finding names and addresses | `Detector` | Presidio with GLiNER PII and spaCy. **Benchmark winner, chosen 15 Dec: GLiNER PII + Chitragupta inside Presidio** (see `docs/decisions/2026-12-15-pii-detectors.md`) | Chitragupta, each layer alone, Presidio's own recognizers | Values missed first, then words wrongly hidden, speed and memory |
| Filling gaps | `LlmProvider` | Mock by default, Splash for real use | Any OpenAI-style endpoint | Fields correctly filled, invented answers rejected |

PyMuPDF is on the brief's list, so it gets a fair test. Its licence is AGPL or paid, so it has to be clearly better to win.

Everything else is settled: Python 3.13, FastAPI, SQLite for data and the job queue, `cryptography`, pytest, and uv to run it.

Benchmarks live in `benchmarks/`, print a table, and save it to `benchmarks/results/`. Their extra tools are an optional install, so the main project stays small.

### What the first tests showed
These were throwaway tests to choose starting picks.

Run on 14 Dec 2026 on an M5 Pro, with made-up text and scans.

**Names fully hidden**, on three sets of text. The third set uses layouts not seen in the first two.

| Layers | Common names (204) | Rarer names, OCR errors (204) | New layouts (168) | Address words, worst set | Other words wrongly hidden, worst set |
|---|---|---|---|---|---|
| Presidio with spaCy only | 61% | 49% | 60% | 25% | 1.9% |
| GLiNER only | 100% | 97% | 97% | 95% | 1.8% |
| Chitragupta only | 100% | 96% | 98% | 75% | 0.8% |
| **Presidio + GLiNER** | **100%** | **99%** | **98%** | **96%** | **3.4%** |
| GLiNER + Chitragupta | 100% | 99% | 99% | 100% | 1.8% |
| All three | 100% | 99.5% | 99% | 100% | 3.4% |

On full-length documents of about 700 words, Presidio + GLiNER hid 98% of names and 95% of address words, in 1.3 seconds each.

The top combinations differ by one to three names, which is too close to call on a test this size. Presidio + GLiNER wins on trust: both are better known than Chitragupta, a seven-week-old model with about 400 downloads. OpenAI Privacy Filter did worse in an earlier round (83% of common names).

**Update, 15 Dec 2026.** The full benchmark (160 fake documents, 6,422 values, scoring names, addresses and IDs) was not close. GLiNER + Chitragupta missed 6.2% of values, and Presidio with spaCy and GLiNER missed 19.5%. Nish chose GLiNER + Chitragupta, still run inside Presidio. The evidence, risks and limits are in `docs/decisions/2026-12-15-pii-detectors.md`.

**Reading scans** (18 pages; share of important values read correctly, ignoring spaces, with the better of raw or cleaned-up images):

| Tool | Clean | Normal scan | Bad scan | Time per page |
|---|---|---|---|---|
| Tesseract | 99% | 85% | 45% | 0.4 to 0.8 s |
| docTR | 100% | 97% | 77% | 1.2 to 1.3 s |
| **RapidOCR** | **100%** | **99%** | **77%** | **0.5 to 0.7 s** |

**Limits of these tests:** they're small, the documents are fake, and I wrote them. They're enough to choose a tool, not to claim accuracy. The evaluation report will measure the finished system.

### Risks we accept
- **About 2% of names still get through** this layer on new layouts, mostly single names such as "Vetrivel". The context rules should catch some of these. A name that every layer misses can't be caught later, which is why deeds stay local.
- **GLiNER is a 1.8 GB download** on first run, and peaked at about 4 GB of memory while loading. Its smaller version is not usable: it caught only 25% of common names.
- **Its weights come in an older file format that can hide code.** We pin the exact version and load it in the mode that reads only numbers. A test confirms that mode is on.
- **RapidOCR sometimes drops spaces,** as in "AadhaarNo.", so our rules must not depend on them.

### Running it
`uv run padpp` starts the API and the worker together on port 8080. The first run downloads the model and creates a private `.env` file with random keys, which git ignores **(my call)**. The model download happens only at startup, before any document is accepted.

Nothing needs installing apart from uv, and Splash is reachable directly. A Dockerfile that runs the same command can be added at the end for anyone who prefers it.

## 11. Reliability and logging

- A job left unfinished by a crash is picked up again, up to three tries. Rerunning replaces the old result.
- Logs accept only a fixed list of fields, so free text can't slip in. Errors log the step and error type, not the message, because messages can contain values.
- Metrics are counted from the database, so the API and worker always agree.
- Limits **(my call)**: 20 MB and 30 pages per file. Damaged or password-protected files fail with a clear code.

## 12. Fake data, tests and measurement

**Documents**, all generated with correct answers alongside:
- 4 bills: BESCOM digital, TANGEDCO digital, TANGEDCO as a noisy tilted scan, and a held-out third board
- 3 deeds: a simple digital one, a multi-page scan with several sellers and buyers, and one containing hidden instructions
- 1 spreadsheet with personal data, and 1 public notice. The notice is also fake, since real ones can name real people **(my call)**.

**The held-out bill: I suggest you write it.** Pick a third board, such as MSEDCL, choose your own labels and layout, and don't show me until the rules are finished. If I write both the rules and the test, the score means little.

**Requirement tests come first.** `docs/requirements.md` lists every requirement in the brief with the test that proves it. The tests are written before the service and are our definition of done. Every fix is proved by undoing it and watching its test fail again. `docs/test-data.md` explains where the fake layouts come from.

**Key tests**
- A spy LLM checks every outgoing prompt against every known personal value, for every sample.
- Each ID detector, including bad checksums and lookalikes that aren't IDs.
- The gateway blocks a prompt with a planted value, and a raw-text call.
- No personal values in the logs or in the database file after a full run.
- After deletion, nothing can be recovered.

**Evaluation report:** field accuracy by document type with rules only and with Splash, detection precision and recall by kind of data, and the **leak rate**: how many real values survived cleaning.

**DESIGN.md** will also cover the threat model, DPDP and Aadhaar rules, measured time for a 5-page scan, LLM cost per document, and scaling to 1 million documents a month.

## 13. Room for the bonuses

All built at the end, except where a small step now avoids rework later.

| Bonus | Now | Later |
|---|---|---|
| Local model | Done by the generic connector | Nothing |
| Human review | Every field has `needs_review` | A list of flagged fields, and an approve or correct action |
| Simple UI | The API returns all it needs | One page: upload, cleaned view, real view |
| Blacking out images | Keep each word's position from OCR | Draw the boxes, then save the page as a flat picture. A box drawn on a PDF leaves the text underneath readable. Splash's image support may help find signatures and photos, locally. |
| Linking documents | Fingerprints stored | A lookup |
| Regional language OCR | Each page records its language. Labels, number words and month names live in one file per language. Text is handled as Unicode throughout, and Indian digits such as ௧ and १ are converted when read. RapidOCR has Tamil, Telugu, Kannada and Devanagari models. | Add Chitragupta as another layer, since it was trained on Indian languages. Translated labels and fake regional documents. |

Order at the end: UI, human review, image blackout. The others only if time is left.

## 14. Build order

1. Project setup, fake data generator
2. Tier 1 and 2 rules, with tests
3. Whole path working for one digital bill, encrypted from the start
4. Detectors, cleaning, vault
5. Gateway, policy, scan, mock and generic connector
6. OCR, deeds, remaining bills
7. Spreadsheets and public notices
8. Measurement, README, DESIGN.md, SUBMISSION.md
9. Bonuses, in the order in section 13, then the Dockerfile

The only fixed limit is submitting by Thursday afternoon. Steps 1 to 8 come first; bonuses fill whatever is left. We never drop the gateway, the no-leak test or the documents.

Where a step needs a tool from section 10, it starts with that tool's benchmark.

After each step I'll explain what was added, where it lives and how to run it, before moving on.

## 15. Left to the builder

Exact keyword weights, database columns, prompt wording, the size of the overlapping pieces, image clean-up settings, and how to treat small OCR spelling differences in names.
