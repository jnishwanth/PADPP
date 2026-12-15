# Submission

## What it does

PADPP reads Indian electricity bills, sale deeds, spreadsheets and public notices, and returns
structured JSON. It hides personal data before any text reaches an LLM, and keeps the originals
encrypted so that only a privileged caller can restore them.

## How to run it

You need Python 3.13 and uv. Then:

```sh
uv run padpp
```

The first start makes a `.env` with random keys, downloads the detector and OCR models into
`models/`, and listens on http://127.0.0.1:8080. README.md shows how to upload a document and
read the result. By default the LLM is a mock that sends nothing; README.md says how to point it
at a real model. Tests: `uv run pytest --requirements -q`. Evaluation:
`uv run python -m evaluation.run --with-llm`.

## Results

I measured these on my Mac (48 GB), with the models, on 16 Dec 2026.

- **Tests:** 3,254 passed, 9 failed, 1 skipped.
- **Requirements:** 48 of 61 are met by tests. Six more (DOC-1 to DOC-6) are met by documents.
  Image redaction (PII-6, a bonus) is not built.
- **Field accuracy:** 97.0% (1,805 of 1,860 fields) over 80 documents, seeds 101 to 110 of 8
  templates. The document type was right in 80 of 80. The weakest were the 5-page scanned deed
  (92.5%) and the notice summary (wrong in 10 of 10). These documents come from the same
  generator the rules were written for. So this measures the rules on layouts they know, not on
  real documents.
- **Finding personal data:** recall 99.97% (3,481 of 3,482 values; one PAN was missed). Precision
  is 96.0% for people and IDs, and 83.9% over every kind. In the detector benchmark, on harder and
  more varied texts, only 63.8% of addresses were hidden.
- **Leaks:** no document had a personal value in a prompt that was sent.
- **Time per document (median):** 0.9 s for a notice, 1.4 to 1.5 s for a digital bill, 2.5 s for
  a scanned bill, 3.7 s for a 3-page deed, 10.3 s for a 5-page scanned deed.
- **LLM:** I ran the evaluation with Qwen4-35B-A3B (Q6_K) on Splash. It was asked once (733
  tokens in, 46 out) and found nothing. The other 10 calls, the notice summaries, were blocked by
  the final scan. So the numbers with and without the LLM are the same, and the LLM's effect is
  unmeasured.

The full numbers are in evaluation/REPORT.md.

Why the 9 tests fail:

- **GW-4 and GW-7:** on BESCOM bills, both name models tag a three-line address that crosses the
  page's columns and takes in the tariff cell. The LLM cannot see "LT-1". This is fail-safe: too
  much is hidden.
- **COST-1:** Chitragupta reads the start of a meter-reading date as a date of birth. The rest of
  the date then trips the final scan, which blocks the call. Fail-safe.
- **EXT-1:** a model's name runs into the next label, "Ward", which is also the field's name, so
  the final scan blocks. Fail-safe.
- **PII-3:** "S. Manimaran" and "MANIMARAN S" get two tokens. This is a real fault that I have not
  fixed. Nothing leaks.
- **OBS-2:** a bug in the test's own helper, which crashes opening the deliberately damaged PDF
  before it uploads it.
- **Two scans in the no-model sweep** (`bill_tangedco_scan`, `deed_multi_scan`): the test checks
  the real models folder for OCR, not the empty one it gives the service. So the scans run with no
  OCR and fail instead of being skipped.
- **One flaky test** (`deed_simple` in the no-model sweep, about 1 run in 6): a hex hash next to
  a random id in the SQLite file reads as the plot number "31-H". It is a chance match, not a
  leak.

## What is done

- A REST API: upload (`POST /documents`), status and result (`GET /documents/{id}`), restore for
  a privileged role (`?rehydrate=true`), erasure (`DELETE /documents/{id}`,
  `POST /erasure-requests`), `/metrics` and `/health`. A background worker with retries.
- Reading digital PDF, scanned PDF and images (RapidOCR, with straightening and rotation), DOCX,
  CSV, XLSX and JSON, including multi-page documents.
- Classification by type and sensitivity, with no LLM.
- Extraction with rules and checks for EB bills (BESCOM and TANGEDCO layouts, including a scan),
  sale deeds (single and multi-page scanned, several parties), spreadsheets (schema and personal
  columns) and public notices (fields, and an LLM summary after a check that nothing personal is
  in them).
- Finding personal data: ID rules with checksums, context rules, two local NER models (GLiNER and
  Chitragupta) run through Presidio, and a safety net for unexplained numbers. Tokens, masking and
  removal are set per kind and level. An encrypted vault per document, with expiry.
- One LLM gateway: a policy per sensitivity level, an injection guard, a final scan that blocks
  when unsure, structured output with checks, retries with backoff, a check that each answer is in
  the text sent, an audit log with no personal data, OpenAI-compatible providers (local and
  external) and a mock by default.
- A generator for synthetic documents, and samples. Benchmarks I used to choose the PDF reader,
  the OCR engine and the detectors (benchmarks/results/).
- Tests: detector unit tests, extraction tests, acceptance tests for each requirement, and a proof
  with stand-in LLMs that no personal value reaches an LLM.
- The evaluation script (evaluation/run.py), run on my Mac with the models.

Some bugs were found and fixed late, each with a test:

- On 15 Dec: a boundary such as "North by - Plot No. 31-H" was taken as a person's name; a deed's
  price was not hidden when the rules missed it; a neighbour's surname wrapped onto the next line
  of a boundary box reached the local model; and a deed flagged for hidden instructions was still
  sent.
- On 16 Dec, the first full run with the models failed 47 tests. Almost every prompt was blocked
  by the final scan, because the name models tagged words like "BESCOM", "Vendor" and "Governor
  of Karnataka" as people. I fixed this, and proved each fix by undoing it and seeing its test fail
  again. Those words are no longer taken as names. A deed's land area is now hidden. A notice's
  office address and an Act's number ("16 of 1908") are not. A model's ID that runs across two
  spreadsheet cells is cut at the cell edge. Details are in docs/build-log.md.

## What is not done

- A benchmark of the local LLM (Splash) filling gaps. The evaluation ran with it, but it was asked
  only once.
- The held-out bill, made by someone who has not seen the code (samples/heldout/).
- Fixes for the known limits below.
- Image-level redaction of scans (a bonus).
- Docker. The service runs with one command, `uv run padpp`.
- Bill layouts beyond BESCOM and TANGEDCO.
- Deed types other than sale deeds (rental agreements, gift deeds, encumbrance certificates).
- HTML input.
- Regional-language text.

## Known limits

- It reads English documents, and two bill layouts. A deed is always treated as RESTRICTED. The
  default LLM is a mock that sends nothing. README.md lists these assumptions.
- The three fail-safe cases above (the tariff inside an address, a meter date read as a date of
  birth, the "Ward" label), and PII-3 (one person, two tokens; nothing leaks). DESIGN.md §7
  explains each.
- Some unusual spellings of an ID get past both the detectors and the final scan: a PAN with a
  space between every character, an email written with [at] and [dot], an account number in
  two-digit groups, and an Aadhaar or phone number written in words. Every Aadhaar spelling I
  tried was caught. A short, unusual ID with fewer than six digits can also pass.
- Masked results (a PAN or phone mask, an Aadhaar's last four digits, dates, boundaries) are kept
  until someone asks for erasure. There is no retention period for results yet.
- The injection guard is a list of phrases. Other guards back it up: the LLM has no tools, the
  document is marked as data, and each answer must be found in the text sent.
- Classification is by keywords. A document it is unsure of is UNKNOWN, and UNKNOWN is never sent
  to an LLM.
- SQLite and local files are fine for one machine. DESIGN.md says what changes for scale.

## What I would do next

- Fix PII-3, then the fail-safe cases above.
- Have someone who has not seen the code make the held-out bill, and benchmark the local LLM on
  the gaps it is asked to fill.
- Collapse single-letter spacing before the final scan, and set a retention period for results.
- When the keyword score is low, ask a local model to classify the cleaned text, instead of going
  straight to UNKNOWN.
- Replace the injection phrase list with a small trained classifier that runs locally.
- Image redaction of scans, and more bill layouts.

## Hours and AI tools

About 12 to 15 hours of my own time (planning, reviewing, deciding and testing); AI agents ran
longer in the background and I've excluded that. The commit history runs from 14 Dec 2026, 05:02
IST to the submission.

AI coding assistants were used throughout, for planning, writing code and tests, and writing
documentation. The tools: Claude Code, Claude Duet, Antigravity CLI, pi, herdr-core (`hc`) for
orchestrating agents from different vendors, and Splash (github.com/incoai/splash) to run the local
LLM on Apple silicon. I reviewed every decision and can explain it. Some decisions and reasoning are
in DESIGN.md.
