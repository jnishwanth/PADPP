# Submission

## Hours spent

**[Nish: fill in.]** The commit history runs from 14 Dec 2026, 05:02 IST to the submission.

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
  and LLM usage.

## What was not completed

- **End-to-end measured numbers** (evaluation/REPORT.md): **[Nish: say whether the Mac run was
  done, and paste the headline numbers, or leave this line.]**
- A benchmark of the local LLM (Splash) filling gaps.
- Image-level redaction of scans (bonus).
- Docker (the service runs with one command, `uv run padpp`).
- Bill layouts beyond BESCOM and TANGEDCO.

## Known issues found late

On 15 Dec two deed bugs were fixed: a boundary such as "North by - Plot No. 31-H" was taken as a
person's name, and a deed's price was not hidden when the rules missed it. Both have tests.

## Use of AI coding assistants

AI coding assistants were used throughout, for planning, writing code and tests, and writing
documentation. **[Nish: name the tools you used.]** Every design decision is mine to explain; the
reasoning is in DESIGN.md and docs/EXPLAIN.md.

## Assumptions

See README.md. In short: English documents, two bill boards, deeds are always RESTRICTED, and the
default LLM is a mock that sends nothing.
