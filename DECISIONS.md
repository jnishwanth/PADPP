# Decisions

The choices that shaped PADPP, each with why it was made, what lost, and the evidence. DESIGN.md
describes the system as it is; this file says why it is that way.

Two habits ran through all of them:
- **Tools were chosen by a benchmark whose winning rule was written down before the run.** The
  rules and results are in `benchmarks/results/`.
- **Each privacy check was proved by removing only that check and watching its own test fail.**
  Checks overlap on purpose, so without this one could hide that another is broken.

## Choosing tools

**PDF text: pdfplumber.** It found 97.4% of printed values, against 96.1% for both pypdfium2 and
PyMuPDF, and it is MIT-licensed. PyMuPDF is AGPL or paid, so it could only win by a clear margin,
and it didn't. *Evidence:* `benchmarks/results/pdf_readers.md`.

**OCR: RapidOCR (PP-OCRv6 small models, ONNX).** It read 98.4% of values after image clean-up, at
0.66 s a page, as Python packages only. Tesseract needs a program installed on the machine, so it
was not run. docTR read fewer values and took 2.27 s a page. The model files are pinned by
SHA-256. *Evidence:* `benchmarks/results/ocr_engines.md`.

**Detectors: GLiNER PII and Chitragupta, plus my own ID, context and known-value rules.** With both
models, 6.2% of personal values were missed in 160 texts. GLiNER alone missed 19.8%, spaCy alone
33.7%, and Presidio's own recognizers with GLiNER 19.1%. The cost is about 6 GB of memory, which is
why a smaller machine could keep only Chitragupta. *Evidence:* `docs/decisions/2026-12-15-pii-detectors.md`.

**No Presidio: the finder runs its detectors itself.** Once spaCy and Presidio's own recognizers
lost the benchmark, Presidio ran with no language model and none of its recognizers: it only passed
calls through. Worse, it drops a result that another of the same type, with an equal or higher
score, contains, which goes against "hide anything any layer finds", so the code had to disguise
each detector's results to stop it. A plain loop over the detectors replaced it. *Evidence:* on the
benchmark's 160 texts (320 calls, with and without known values) the findings were identical, all
16,737 of them; finding took 812 s instead of 829 s, importing the finder 0.03 s instead of 1.8 s,
peak memory 4.60 GB instead of 4.66 GB, and spaCy, thinc, blis and phonenumbers left the service's
install. Presidio stays in the `benchmarks` dependency group, so the old benchmark can be run again.

**Storage: SQLite and encrypted files, with the job queue in a table.** One machine needs no
Redis or PostgreSQL, and the whole service starts with one command. DESIGN.md §5 says what changes
at a million documents a month.

## Privacy

**No model sees raw text, local ones included.** The brief only forbids raw confidential text
going to an *external* LLM. I went further: the gateway accepts only a `CleanText`, which only
`privacy/` can make. One rule with no exceptions is easy to prove with one test. A "local" server
can be any machine on a private network, with its own logs.

**Hide anything any layer finds.** A value is hidden if any detector, rule or the extraction rules
found it, even when another layer disagrees. This over-hides about 4% of harmless words. That costs
fields, never privacy.

**A final scan of every prompt, which blocks when unsure.** It looks for every hidden original in
any spelling, name parts, ID shapes with odd spacing or OCR letters, and long numbers nothing
explained. Any hit blocks the call. *Instead of:* trusting the detectors. *Evidence:* the spy test
in `tests/integration/test_no_pii_reaches_llm.py`.

**Tokens, masks or removal per kind and level, in `config/redaction.yaml`.** Tokens are the same
for the same person throughout a document, so an LLM can still follow "<PERSON_1> sells to
<PERSON_2>". A name written two ways ("S. Manimaran", "MANIMARAN S") gets one token only if it
fits every spelling already seen. When unsure, it gets a new token.

**Aadhaar: the vault keeps only the last four digits.** Nothing needs the full number back, and
the DPDP and Aadhaar rules limit storing it. A PAN is kept whole, so a permitted user can restore it.

**A deed hides more than the brief marks.** Duty and fee are a fixed share of the price, so they
give it away. Village, taluk and district with a survey number point to one plot and its owner.
The area's unit is hidden too, because the brief locks the whole property description, "extent/area
with unit" (the DEED-3 test checks every part). The sub-registrar's office is shown, even when it
carries the taluk's name: it is a public office, and the brief lists it with the document's
registration details, not with the locked property description.

**One key per document, sealed by a master key; erasure destroys the key first.** Once its key is
gone, what is left of a document cannot be read, even if a stray copy of its file or vault rows
survives. (A database backup taken before the erasure still holds the sealed key; production
would keep keys in a KMS.)

## Classifying

**Weighted keywords, not a model.** The brief allows keywords, layout, a local model, or an LLM on
redacted text. Keywords are local, explainable (the scores show why), repeatable and fast. A type
needs a score of at least 6, and 1.5 times the runner-up. *Evidence:* 17 of 20 documents the
keywords were never tuned on (`samples/unseen/`).

**When unsure, `UNKNOWN`, and `UNKNOWN` is `RESTRICTED`.** No fields are read. A wrong guess can
only make a document stricter, never looser. In the unseen set, every miss went stricter, and no
private document was typed public.

**For an `UNKNOWN` document, a local model may suggest a type (`src/padpp/suggest.py`).** The brief
allows a small local model to classify. It is asked only when a local model is set up, only with
cleaned text, only when every detector ran, and never for a document with hidden instructions.
Its answer must be one of three types, and the keywords must have found at least one word of that
type. With the default mock, or no local model, nothing is sent, as before.

**A model never sets the level.** `UNKNOWN` is already the strictest, so a model could only lower
it, and a document can carry instructions meant to talk it down. A document typed by the model
stays `RESTRICTED`, gets the warning `type_from_local_model`, and every field is flagged for
review. *Evidence:* `tests/integration/test_type_suggestion.py`; each guard was removed in turn,
and its test failed.

## Extracting

**Rules first; the LLM only for gaps.** A required field that is missing or below 0.6 confidence
is a gap. A complete bill makes no LLM call (a test checks this), and a document makes at most
one call, with only the sections that can hold the missing fields.

**A new board is a YAML file.** Labels, keywords and units for a board live in `config/boards/`.
`BILL-2` adds an invented board with one file and reads its bill.

**Confidence is about reading, on a fixed scale.** Rules on digital text start at 0.95. OCR gives
0.90 × the engine's word score. An LLM is held at 0.7 or less. A failed check multiplies by 0.55,
which drops a value below 0.6, so it gets a second reader. Below 0.75 a person is asked to look.

**An LLM's answer must be found in the text it was sent.** Otherwise it is dropped. Any field an
LLM filled is flagged for review.

**Labels count only at the start of a cell.** Without this, "Tax" matched "Interest on Tax". A
wrapped address is joined by the same left edge or the same right edge (the Tamil Nadu bill sets
its address against the right).

## The gateway

**One gateway for every call.** A test fails if a network library is imported anywhere in
`src/padpp/` outside `gateway/` and `setup_models.py`, including imports by name at run time.

**The default LLM is a mock that sends nothing.** The service must work, and be safe, with no model
or key. `PADPP_DEMO_LLM=1` adds a mock that keeps the prompts it is sent, so a reviewer can watch.

**A "local" URL must resolve to this machine or a private network,** or the service does not
start. RESTRICTED documents go only there.

**Injection: a phrase guard backed by three others.** The LLM has no tools, the document is marked
as data, and each answer must be in the text sent. The phrase list is English, and sees through
look-alike letters and invisible joins. A trained local classifier is the upgrade.

## Reading files safely

**The kind of a file comes from its bytes, never its name.** Anything unknown is `415`.

**PDFs are read in a child process with time and memory limits, after a guard.** The guard refuses
bombs (huge content, nested forms, millions of characters) before a page is built. A crafted 32 KB
PDF that would take gigabytes is refused in under 2 s.

**OCR memory is capped.** A big page is shrunk to A4 at 300 dpi, the detector sees at most 2,000
dots a side, and lines are read one at a time. One ordinary page went from 2.4 GB to 1.05 GB.

## Running it

**One command, `uv run padpp`, makes its own keys and fetches pinned models.** The brief allows "a
single documented command". There is no Docker file, because an untested one is worse than none.

**The worker is a separate process (`spawn`), with a time limit and retries.** A crashed job waits
30 s, then 60 s, and the third crash is `processing_failed`. A known error code fails at once.

**Logs are JSON with a fixed list of fields, and each value must be a short code.** There is no
field for a message, so an exception's text, which can quote the document, cannot reach a log.

**No `/docs` page.** FastAPI's API pages load scripts from the internet.

## Testing

**Tests before code, and a requirement counts as met only when all its tests pass.** Each line of
`docs/requirements.md` has tests tagged with its ID, and `uv run pytest --requirements` prints
the status. A skipped test never counts.

**The requirement tests were themselves tested,** against a crude fake service written outside the
repo. An honest fake passed them all. A fake with one fault at a time (73 faults, such as a
viewer seeing a real name, or no final scan) was caught each time by the test meant for it.

**Documents nobody tuned on.** The generator's documents come from the same templates the rules
were written for, so they flatter the rules. A held-out bill (`samples/heldout/`) and 20 unseen
documents (`samples/unseen/`) were written by separate agents that never saw the code.

**Dev and test bills, split before they existed.** Ten bills in new layouts (`samples/layouts/`):
fixes came only from why the five dev bills missed fields, and only general ones; the five test
bills and the held-out bill were measured before and after, never diagnosed. On the test bills
the rules went from 52% to 68% of fields (the held-out bill from 12 to 14 of 17); on the dev
bills, which the fixes were found on, from 58% to 96%. That gap is the honest size of what tuning
on examples is worth.

**A board with no board file still gets its name and state, or the LLM is asked.** The short name
printed in brackets after the board's full name counts when its letters are initials of that name
("Maharashtra State Electricity Distribution Co. Ltd. (MSEDCL)"), which keeps out words such as
"(ORIGINAL)". The state is the first one named in the letterhead or the service address, from
the fixed list of states and union territories. Neither is a list of boards, so a new board needs
no new words. The state is read from the service address before the letterhead, because a
letterhead may give a head office in another state. When neither rule finds them, they are gaps
the local model is asked to fill, and if still missing they are listed under
`required_field_missing`: optional to the rules, but the brief lists both among a bill's minimum
fields.

## Rules the code enforces

Each rule is checked by a test or a guard, named here.

1. **No real person's document or details** in the repo: every document is made by `synthetic/`,
   and `tests/test_synthetic.py` checks every generated ID against the made-up shapes in
   `docs/test-data.md`.
2. **No personal value, file name or exception message** in a log, warning, error reply or temp
   file; errors carry codes only (OBS-1, `tests/integration/test_full_sweep.py`).
3. **No network library outside `src/padpp/gateway/`**, except `setup_models.py` (GW-1,
   `tests/test_no_hidden_imports.py`).
4. **The gateway never gets raw text:** only a `CleanText`, which only `privacy/` can make; anything
   else raises `TypeError` (`tests/gateway/test_gateway.py`).
5. **`doctypes/` never imports `privacy`, `gateway`, `storage` or `api`** (`tests/test_boundaries.py`).
6. **No secret and no `.env` in the repo** (SEC-1).

The privacy checks overlap on purpose, so one can hide that another is broken. While building,
I proved each check by removing only that check and seeing its own test fail.
