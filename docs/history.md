# History

PADPP began as a take-home assignment; the original brief is [brief.md](brief.md). The git tag
`submission` is what was handed in (its commit is from 16 Dec 2026, 03:30 IST), and everything
after it is on `main` (`git log submission..main`). This file was the hand-in's `SUBMISSION.md`.
It is kept as the record of what was done for the brief, what came after, and the hours and AI
tools. The measured results are now in [results.md](results.md).

## After the submission tag

Work after the tag is on `main`, and the results in results.md are for `main`. The changes, in
full and dated in `git log submission..main`:

- **IDs and look-alikes:** an ID written with any dash, a soft hyphen or an invisible break is
  caught by the detector, the safety net and the final scan; hidden instructions are seen
  through look-alike letters and invisible joins.
- **One person, one token:** a name with and without a title ("Thiru.") gets one token (PII-3).
- **Notices:** the title and authority hide a name the detectors find; a law cited by number and
  year is no longer hidden, so the 10 notice summaries are sent as public text.
- **Formats and types:** HTML and multi-page TIFF are read; a JSON object is one row; extra
  sheets are warned `other_sheets_ignored`; an encumbrance certificate is `UNKNOWN`.
- **Spreadsheets:** personal columns follow `config/redaction.yaml` and can be restored from the
  vault; dates and amounts in typed columns are no longer over-hidden.
- **Evaluation:** the notice-summary scoring and the held-out amounts are fixed, the held-out bill
  is added, and REPORT.md was run again.
- **Tests:** four tests that had asked the LLM for a field the final scan blocks (fail-safe, no
  leak) now ask for another; the BESCOM tariff limit has its own strict `xfail` test. Three
  tests had bugs of their own, and a flaky storage check is fixed.
- **For a reviewer:** the first start logs each model download and what a missing model turns
  off; `PADPP_DEMO_LLM=1` shows the prompts the gateway sends; the PDF-bomb tests measure each
  process's own memory, so they pass on Linux too; README cut down and "confidence" explained.
- **Classification measured on documents nobody tuned on:** 20 written by an agent that never saw
  the code (`samples/unseen/`), 17 typed right, every miss stricter.
- **A local model may type an `UNKNOWN` document**, from cleaned text only; it stays `RESTRICTED`
  (DECISIONS.md).
- **Clean-up:** the build log, the scripts that re-ran each fix's proof, and the plan's task
  numbers are gone from the repo (git history keeps them). The choices and their evidence are in
  DECISIONS.md. `uv run pytest --fast -n 8` runs the suite without the NER models in about 1.5
  minutes. Presidio, which only passed calls through, is removed; the findings on the benchmark's
  160 texts are identical without it. The known limits are one list, in DESIGN.md §7.
- **After the hand-in (17 Dec):** the memory tests read each process's own peak, so they pass on
  Linux; the final scan also stops a PAN written one letter to a box ("A B C D E 1 2 3 4 F");
  `PADPP_KEEP_RESULTS_DAYS` erases results after a set period (off by default).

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
  Chitragupta), and a safety net for unexplained numbers. Tokens, masking and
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
- On 16 Dec, the first full run with the models showed almost every prompt blocked by the final
  scan, because the name models tagged words like "BESCOM", "Vendor" and "Governor of Karnataka"
  as people. Nothing leaked, but nothing was sent either. I fixed this, and proved each fix by undoing it and seeing its test fail
  again. Those words are no longer taken as names. A deed's land area is now hidden. A notice's
  office address and an Act's number ("16 of 1908") are not. A model's ID that runs across two
  spreadsheet cells is cut at the cell edge.
- After the tag: see "After the submission tag" above.

## What is not done

- A benchmark of the local LLM (Splash) filling gaps. It was asked 12 times, mostly for notice
  summaries, so its effect on harder documents is still unmeasured.
- A with-LLM measure on the new layouts (`samples/layouts/`). The rules alone get 68% of the test
  bills' fields; the LLM is asked for the rest but was not run on them.
- Fixes for the known limits below.
- Image-level redaction of scans (a bonus).
- Docker. The service runs with one command, `uv run padpp`.
- Bill layouts beyond BESCOM and TANGEDCO.
- Deed types other than sale deeds. Rental agreements and encumbrance certificates are UNKNOWN
  and read no fields; a gift deed is read as a sale deed.
- Regional-language text: a document in Tamil or Hindi alone is UNKNOWN (RESTRICTED), read no
  further.

## Known limits

The full list is in DESIGN.md §7: accuracy, what can still get through, the fail-safe cases, and
scope.

## What I would do next

- Fix the fail-safe cases above.
- Make several more bills with someone who has not seen the code (one is in samples/heldout/), and
  benchmark the local LLM on the gaps it is asked to fill.
- Collapse single-character spacing before the final scan for every ID shape (the PAN shape
  already allows it).
- Measure the local model's type suggestion (built, tested with stand-in models) with a real local
  model on the unseen documents in `samples/unseen/`.
- Replace the injection phrase list with a small trained classifier that runs locally.
- Image redaction of scans, and more bill layouts.

## Hours and AI tools

About 12 to 15 hours of my own time (planning, reviewing, deciding and testing); AI agents ran
longer in the background and I've excluded that. The commit history runs from 14 Dec 2026, 05:02
IST to the submission tag; the commits after the tag are listed by `git log submission..main`.

AI coding assistants were used throughout, for planning, writing code and tests, and writing
documentation. The tools: Claude Code, Claude Duet, Antigravity CLI, pi (a terminal coding
agent), herdr-core (`hc`, a tool for running agents from different vendors together), and Splash
(github.com/incoai/splash) to run the local LLM on Apple silicon. I reviewed every decision and can explain it. Some decisions and reasoning are
in DESIGN.md.
