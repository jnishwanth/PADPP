# Submission

## Hours spent

About 12-15 hours of my own time, not counting time spent waiting for benchmarks and test runs.
The commit history runs from 14 Dec 2026, 05:02 IST to the submission. I started a little late
due to circumstances.

## What was completed

- REST API: upload (`POST /documents`), status and result (`GET /documents/{id}`), restore for a
  privileged role (`?rehydrate=true`), erasure (`DELETE /documents/{id}`,
  `POST /erasure-requests`), `/metrics`, `/health`. Asynchronous worker with retries.
- Reading: digital PDF, scanned PDF and images (RapidOCR, with straightening and rotation), DOCX,
  CSV, XLSX, JSON; multi-page documents.
- Classification by type and sensitivity without any LLM.
- Extraction with rules and validation for: EB bills (BESCOM and TANGEDCO layouts, including a
  scan), sale deeds (single and multi-page scanned, several parties), spreadsheets (schema and PII
  columns), public notices (fields and an LLM summary after a no-PII check).
- Privacy: ID rules with checksums, context rules, two local NER models (GLiNER, Chitragupta) via
  Presidio, a safety net for unexplained numbers; tokens, masking and removal configured per kind
  and level; an encrypted per-document vault with expiry.
- LLM gateway: one module, a policy per sensitivity level, injection guard, fail-closed pre-send
  scan, structured output with validation, retries with backoff, grounding check, audit log
  without PII, OpenAI-compatible providers (local and external) and a mock by default.
- Synthetic data generator and samples; benchmarks used to choose the PDF reader, OCR engine and
  PII detectors (benchmarks/results/).
- Tests: detector unit tests, extraction tests, acceptance tests per requirement, and a spy-based
  proof that no personal value reaches an LLM.
- Evaluation script (evaluation/run.py) for field accuracy, PII precision/recall, leaks, speed
  and LLM usage, run on the Mac with the models (evaluation/REPORT.md).

## Measured results (16 Dec 2026, on the Mac with the models)

- **Tests:** 3,254 passed, 9 failed, 1 skipped. **Requirements met by tests: 48 of 61**; six
  more (DOC-1 to DOC-6) are met by documents, and image redaction (PII-6, a bonus) is not built.
- **Why the 9 fail:**
  - GW-4 (`test_a_good_reply_after_a_broken_one_is_used`) and GW-7
    (`test_the_same_bill_works_with_the_mock_and_with_an_openai_style_server`): on BESCOM bills
    both name models tag a three-line address that crosses the page's columns and takes in the
    tariff cell, so the LLM cannot see "LT-1". Fail-safe: too much hidden.
  - COST-1 (`test_a_complete_bill_makes_no_llm_call[bill_bescom]`): Chitragupta reads the start of
    a meter-reading date as a date of birth; the rest of the date then trips the final scan, which
    blocks the call. Fail-safe.
  - EXT-1 (`test_a_new_type_is_protected_before_any_llm_sees_it`): a model's name runs into the
    next label, "Ward", which is also the field's name, so the final scan blocks. Fail-safe.
  - PII-3 (`test_a_name_written_two_ways_has_one_token_and_two_people_have_two`): "S. Manimaran"
    and "MANIMARAN S" get two tokens. A real fault, not yet fixed; nothing leaks.
  - OBS-2 (`test_documents_llm_calls_redactions_and_failures_are_counted`): a bug in the test's
    own helper, which crashes opening the deliberately damaged PDF before uploading it.
  - Two `test_full_sweep` no-model cases (`bill_tangedco_scan`, `deed_multi_scan`): the test's
    skip checks the real models folder, not the empty one it gives the service, so the scans run
    with no OCR and fail instead of being skipped.
  - One flaky `test_full_sweep` case (`deed_simple`, about 1 run in 6): a hex hash next to a
    random id in the SQLite file reads as the plot number "31-H". A chance match, not a leak.
- **Field accuracy:** 97.0% (1,805 of 1,860 fields) over 80 documents (seeds 101 to 110 of 8
  templates); document type right in 80 of 80. Weakest: the 5-page scanned deed (92.5%) and the
  notice summary (wrong in 10 of 10). **These documents come from the same generator the rules
  were written for**, so this measures the rules on known layouts, not on real documents.
- **Personal data found:** recall 99.97% (3,481 of 3,482 values; one PAN missed); precision 96.0%
  for people and IDs, 83.9% over every kind. On the harder, varied texts of the detector
  benchmark, addresses were only 63.8% hidden.
- **Leaks:** 0 documents with a personal value in a prompt that was sent.
- **Time per document (median):** 0.9 s for a notice, 1.4 to 1.5 s for a digital bill, 2.5 s for a
  scanned bill, 3.7 s for a 3-page deed, 10.3 s for a 5-page scanned deed.
- **LLM:** run with Qwen4-35B-A3B (Q6_K) on Splash. It was asked once (733 tokens in, 46 out) and
  found nothing; 10 other calls (notice summaries) were blocked by the final scan. So the
  numbers with and without the LLM are the same, and the LLM's effect is unmeasured.

## What was not completed

- A benchmark of the local LLM (Splash) filling gaps. The evaluation ran with it, but it was asked
  only once.
- The held-out bill made by someone who has not seen the code (samples/heldout/).
- Fixes for the limits above (DESIGN.md §7).
- Image-level redaction of scans (bonus).
- Docker (the service runs with one command, `uv run padpp`).
- Bill layouts beyond BESCOM and TANGEDCO.

## Known issues found late

On 15 Dec two deed bugs were fixed: a boundary such as "North by - Plot No. 31-H" was taken as a
person's name, and a deed's price was not hidden when the rules missed it. Also on 15 Dec: a
neighbour's surname wrapped onto the next line of a boundary box reached the local model, and a
deed flagged for hidden instructions was still sent. All have tests.

On 16 Dec the first full run with the models on the Mac failed 47 tests. Almost every prompt was
blocked by the final scan, because the name models tagged words like "BESCOM", "Vendor" and
"Governor of Karnataka" as people. Fixed, with tests, each proved by undoing it: those words are
no longer taken as names, a deed's land area is hidden, a notice's office address and an Act's
number ("16 of 1908") are not, and a model's ID that runs across two spreadsheet cells is cut at
the cell edge. Details in docs/build-log.md.

## AI coding assistants and tools used

AI coding assistants were used throughout, for planning, writing code and tests, and writing
documentation. The tools: Claude Code, Antigravity CLI, pi, herdr-core (`hc`) for orchestrating
agents from different vendors, and Splash (github.com/incoai/splash) to run the local LLM on
Apple silicon. I reviewed every decision and can explain it. Some decisions and reasoning are in
DESIGN.md and docs/EXPLAIN.md.

## Assumptions

See README.md. In short: English documents, two bill boards, deeds are always RESTRICTED, and the
default LLM is a mock that sends nothing.
