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

- **Tests:** with the models, 3,451 passed, 0 failed, 1 skipped and 1 expected failure (the BESCOM
  tariff limit, DESIGN.md §7). Without the detector models, no test fails; the tests that need
  them skip with a reason.
- **Requirements:** 53 of 61 are met with the models. The other eight: DOC-1 to DOC-6 are met by
  documents (checked by review, not by a test); image redaction (PII-6, a bonus) is not built;
  GW-4 shows "NOT CHECKED" only because the strict-xfail test of the BESCOM tariff limit carries
  its tag. GW-4's three checking tests pass.
- **Field accuracy:** 97.3% with rules only (1,817 of 1,867 fields) and 97.4% with Qwen (1,819 of
  1,867), over 81 documents: 80 synthetic ones (seeds 101 to 110 of 8 templates, 97.6%, 1,805 of
  1,850) and the held-out bill. The document type was right in 81 of 81. The weakest was the
  5-page scanned deed (92.5%). The synthetic documents come from the same generator the rules
  were written for. So this measures the rules on layouts they know, not on real documents.
  The held-out bill (made by an independent agent, a layout the rules never saw) scores 12 of 17
  with rules only and 14 of 17 with the LLM. It is one bill: a first look, not a measure.
- **Finding personal data:** recall 99.97% (3,487 of 3,488 values; one PAN was missed). Precision
  is 95.7% for people and IDs, and 85.6% over every kind. In the detector benchmark, on harder and
  more varied texts, only 63.8% of addresses were hidden.
- **Leaks:** no document had a personal value in a prompt that was sent (12 prompts sent, none blocked).
- **Time per document (median):** 1.4 s for a notice (4.3 s with the LLM summary), 1.4 to 1.5 s
  for a digital bill, 2.4 s for a scanned bill, 3.7 s for a 3-page deed, 5.2 s for a spreadsheet,
  10.3 s for a 5-page scanned deed.
- **LLM:** I ran the evaluation with Qwen4-35B-A3B (Q6_K) on Splash. It was asked 12 times, and
  all 12 prompts were sent (511 tokens in, 289 out per call). Ten were notice summaries (all ten
  written, sent as public text after the detectors found nothing personal), one filled nothing
  for a deed, and one filled two fields of the held-out bill (12 to 14 of 17). On the synthetic
  documents the numbers with and without the LLM are the same, because the rules fill almost
  every field.

The full numbers are in evaluation/REPORT.md.

Why 9 tests failed on the submission commit, and what happened after:

- **GW-4, GW-7, COST-1, EXT-1:** each came from a fail-safe limit (the tariff inside a BESCOM
  address, a meter date read as a date of birth, the label "Ward" taken into a name). Too much is
  hidden; nothing leaks. The tests now ask the LLM for a field the final scan does not block. The
  BESCOM tariff has its own strict xfail test (the limit remains, DESIGN.md §7).
- **PII-3:** "S. Manimaran" and "MANIMARAN S" got two tokens. Fixed after the tag (a title such as
  "Thiru." no longer counts when names are compared).
- **OBS-2:** a bug in the test's own helper. Fixed in the test.
- **Two scans in the no-model sweep:** the test checked the real models folder, not the empty one
  it gave the service. Fixed in the test.
- **One flaky test:** a chance match of "31-H" (later also "aur" and "31h") in the encrypted bytes.
  Fixed: the check reads text runs only.
None of these is a leak. The suite now has no failures (see "Tests" above).

## What is done

- A REST API: upload (`POST /documents`), status and result (`GET /documents/{id}`), restore for
  a privileged role (`?rehydrate=true`), erasure (`DELETE /documents/{id}`,
  `POST /erasure-requests`), `/metrics` and `/health`. A background worker with retries.
- Reading digital PDF, scanned PDF and images (RapidOCR, with straightening and rotation),
  multi-page TIFF, DOCX, HTML, CSV, XLSX and JSON, including multi-page documents.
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
- After the tag: IDs written with any dash, soft hyphen or invisible break are caught by every
  layer; look-alike letters in hidden instructions; one person, one token; a notice's title and
  authority hide names; an encumbrance certificate is no longer read as a sale deed; HTML, TIFF
  and a JSON object are read. The full list is in README.md ("After the submission tag").

## What is not done

- A benchmark of the local LLM (Splash) filling gaps. It was asked 12 times, mostly for notice
  summaries, so its effect on harder documents is still unmeasured.
- More than one held-out bill. One was made by an independent agent after the tag
  (samples/heldout/); one is a first look, not a measure.
- Fixes for the known limits below.
- Image-level redaction of scans (a bonus).
- Docker. The service runs with one command, `uv run padpp`.
- Bill layouts beyond BESCOM and TANGEDCO.
- Deed types other than sale deeds. Rental agreements and encumbrance certificates are UNKNOWN
  and read no fields; a gift deed is read as a sale deed.
- Regional-language text: a document in Tamil or Hindi alone is UNKNOWN (RESTRICTED), read no
  further.

## Known limits

- It reads English documents, and two bill layouts. A deed is always treated as RESTRICTED. The
  default LLM is a mock that sends nothing. README.md lists these assumptions.
- The three fail-safe cases above (the tariff inside an address, a meter date read as a date of
  birth, the "Ward" label), and PII-3 (one person, two tokens; nothing leaks). DESIGN.md §7
  explains each.
- Some unusual spellings of an ID get past both the detectors and the final scan: a PAN with a
  space between every character, an email written with [at] and [dot], an account number in
  two-digit groups, and an Aadhaar or phone number written in words. Every Aadhaar spelling I
  tried was caught, including with any dash, soft hyphen or invisible break between the groups
  (after the tag; before it, the last three passed). A short, unusual ID with fewer than six
  digits can also pass.
- Masked results (a PAN or phone mask, an Aadhaar's last four digits, dates, boundaries) are kept
  until someone asks for erasure. There is no retention period for results yet.
- A personal column of a spreadsheet follows `config/redaction.yaml` for its kind (a token, a
  mask or nothing), and `?rehydrate=true` brings the cells back from the vault (an Aadhaar only
  as its last four digits). A spreadsheet reads its first sheet only (a warning says so).
- On a notice written in other wordings, the reference number or issuing authority can be missed.
- The injection guard is a list of phrases. Other guards back it up: the LLM has no tools, the
  document is marked as data, and each answer must be found in the text sent.
- Classification is by keywords. A document it is unsure of is UNKNOWN, and UNKNOWN is never sent
  to an LLM.
- SQLite and local files are fine for one machine. DESIGN.md says what changes for scale.

## What I would do next

- Fix the fail-safe cases above.
- Make several more bills with someone who has not seen the code (one is in samples/heldout/), and
  benchmark the local LLM on the gaps it is asked to fill.
- Collapse single-letter spacing before the final scan, and set a retention period for results.
- When the keyword score is low, ask a local model to classify the cleaned text, instead of going
  straight to UNKNOWN.
- Replace the injection phrase list with a small trained classifier that runs locally.
- Image redaction of scans, and more bill layouts.

## Hours and AI tools

About 12 to 15 hours of my own time (planning, reviewing, deciding and testing); AI agents ran
longer in the background and I've excluded that. The commit history runs from 14 Dec 2026, 05:02
IST to the submission tag; the commits after the tag are listed by `git log submission..main`.

AI coding assistants were used throughout, for planning, writing code and tests, and writing
documentation. The tools: Claude Code, Claude Duet, Antigravity CLI, pi, herdr-core (`hc`) for
orchestrating agents from different vendors, and Splash (github.com/incoai/splash) to run the local
LLM on Apple silicon. I reviewed every decision and can explain it. Some decisions and reasoning are
in DESIGN.md.
