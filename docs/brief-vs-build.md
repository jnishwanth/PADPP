# What the EY brief asks for, and what PADPP built

Written on 15 Dec 2026 from the brief (EY_Take_Home_Assignment_Secure_Document_Parser.md) and
the code on `duet/finish`. "Verified" means a test ran here (Linux, no models). "Not run" means it
needs the models or Splash on the Mac.

## Scoring areas

| Weight | Area | Where PADPP stands |
|---|---|---|
| 30% | Privacy and security | Strong. Two detector layers and a context layer, reversible tokens and masking from config/redaction.yaml, an encrypted per-document vault with expiry, one gateway with a policy per sensitivity level, a pre-send scan that blocks when unsure, an injection guard, an audit log with prompt hashes only. **Not yet proven with models**: the "no PII reaches the LLM" test (LEAK-1) needs GLiNER on the Mac. |
| 20% | Extraction | Bills (two board layouts plus a scan), deeds (single, multi-page scan, injection trap), spreadsheets, notices, with checks such as units = current - previous and price in words = figures. Accuracy numbers are **not run**. |
| 20% | Architecture and code | Clear modules: readers, classify, doctypes, privacy, gateway, storage, api. New document type = a handler and config. 10,600 lines of source is large for the brief. |
| 15% | Testing and evaluation | Many tests (about 1,340 test functions, about 3,000 with parameters). The evaluation script exists; **REPORT.md has no numbers yet**. |
| 10% | Pragmatism | Rules first, the LLM only for gaps, no LLM for spreadsheets. Some parts go far past the brief (below). |
| 5% | Docs and explaining | **README.md, DESIGN.md and SUBMISSION.md are missing.** There is a lot of internal documentation instead (docs/guide, docs/build-log.md). |

## Deliverables

| Deliverable | State |
|---|---|
| Source with history | Done (350+ commits). |
| README.md | **Missing.** |
| DESIGN.md (2-4 pages, diagram, data flow, threat model, trade-offs, 1M docs/month, DPDP) | **Missing.** |
| Synthetic dataset (3 bills from 2 boards, 1 scanned; 2 deeds; 1 PII spreadsheet; 1 public doc) | Done: samples/ plus the generator in synthetic/. |
| Tests: PII detector unit tests, no-PII-to-LLM proof, extraction tests | Written. The proof needs models to run fully. |
| Evaluation report (field accuracy, PII precision/recall) | Script done (evaluation/run.py). **Numbers not run.** |
| SUBMISSION.md (hours, done, not done, AI use) | **Missing.** Nish supplies the hours. |
| One command to run | `uv run padpp`. No Docker. |

## Beyond what the brief asks

These score little and cost the most to explain:

- A PDF sandbox and "PDF bomb" guards (readers/sandbox.py, readers/pdf_guard.py, about 480 lines
  and many tests).
- Two NER models (GLiNER and Chitragupta) where the brief asks for one technique plus patterns.
- Benchmarks of several PDF readers, OCR engines and PII detectors (benchmarks/).
- A requirement-ID test plugin, prove-fix scripts and an eight-chapter internal guide.
- Digits and names in several Indian scripts.

None of this is wrong. It is depth the panel did not ask for, and the brief says "a well-built
narrow solution scores higher than a broad, fragile one". Framed honestly, it shows care. Left
unexplained, it looks like scope creep.

## Missing or weak against the brief

- README, DESIGN, SUBMISSION: required, and worth more than any code change tonight.
- Measured numbers: accuracy, precision/recall, latency for a 5-page scan, cost per document.
  Only the Mac can produce them.
- Image-level redaction: optional (bonus). Not built.
- Docker: optional. `uv run padpp` is accepted ("or a single documented command").

## Recommendation for tonight

1. **Cut nothing.** Deleting working code at midnight risks breaking the end-to-end flow, which is
   what scores. Freeze features instead.
2. Write README.md, DESIGN.md and SUBMISSION.md from what the code does. Say plainly what goes
   beyond the brief and why, and what was not measured.
3. Run the tests and the evaluation on the Mac (docs/mac-runbook.md) and paste the real numbers
   into README.md and evaluation/REPORT.md. If time runs out, submit with "not measured" written
   where the numbers would be.
4. Study docs/EXPLAIN.md for the walkthrough.
5. Merge duet/finish into main yourself after the Mac test run.
