# PADPP design

## 1. Architecture

```
 client ──POST /documents──> api/ ──> storage/ (original sealed with the document's key)
                                │
                                v
                         worker.py (queue in SQLite, retries, time limit)
                                │
 ┌──────────────────────── pipeline.py ─────────── TRUSTED ZONE ─────────────────────────┐
 │ ingestion    readers/    PDF text (sandboxed), RapidOCR for scans and TIFF, DOCX, HTML, tables │
 │ classify     classify/   weighted keywords per type -> type; type + findings -> level   │
 │ extraction   doctypes/   one handler per type: rules, config per board (config/boards/) │
 │ validation   doctypes/   units vs readings, total vs parts, price in words vs figures   │
 │ redaction    privacy/    detectors -> tokens / masks / removal -> CleanText; vault      │
 └──────────────────────────────────────┬─────────────────────────────────────────────────┘
                                        │ CleanText only (a type only privacy/ can make)
                                 gateway/ policy -> injection guard -> pre-send scan
                                        │                       └ any doubt: blocked, logged
                          ┌─────────────┴─────────────┐
                   local model (Splash,          external model
                   Ollama, vLLM)                 (mock by default)
                                        │
        answer must appear in the text sent (a summary: no ID shape) -> merged -> checks run again
                                        │
                         storage/ (results with tokens, audit of every call)
 client <──GET /documents/{id}──  tokens and masks; ?rehydrate=true (privileged) -> vault
```

Each box is a package with one job. `doctypes/` cannot import privacy, gateway, storage or api;
only `gateway/` may import a network library (a test enforces both). A new document type is a
folder in `doctypes/` with its fields, rules and floor sensitivity, plus keywords in
`config/languages/en.yaml`; a test adds a property-tax receipt this way (EXT-1).

## 2. Where personal data is, and where it is not

| Place | Personal data? | How it is protected |
|---|---|---|
| Upload in memory | Yes | Never logged; size and type checked first |
| Original file on disk | Yes | AES-256-GCM with a per-document key; deleted after 24 h (configurable) |
| Worker memory while reading | Yes | Separate process for PDF parsing; errors carry codes only, never messages |
| Cleaned text, prompts | **No** | Tokens (`<PERSON_1>`), masks or removal per `config/redaction.yaml`; pre-send scan |
| External LLM | **No** | Cleaned text only; RESTRICTED documents never go there |
| Local LLM | **No** (cleaned) | Same cleaned text; stays on the machine |
| Results in the database | Masked only | Tokens and masks: a PAN or phone mask, an Aadhaar's last four digits, dates and boundaries. A name the detectors find inside a notice's title or authority or a deed's boundary is a token; with no detectors running, a boundary is null. A spreadsheet's personal cells are tokens or masks, as for any field. **Kept until erasure is requested**; no retention period yet |
| Vault | Yes | Sealed with the document's key; Aadhaar kept masked; expires after 30 days |
| Logs, metrics, audit | **No** | Event names, IDs, counts, prompt hashes; a test scans every log line |
| Rehydrated reply | Yes | Privileged key only |

## 3. Threat model

| Threat | Mitigation |
|---|---|
| A detector misses a value | Three layers (ID rules with checksums, context words, two NER models) plus values the rules read; any overlap is hidden. A safety net hides any long number or code nothing explained. |
| A missed value reaches the prompt | Final pre-send scan of the whole prompt: every hidden original in any spelling, name parts, ID shapes with odd spacing or OCR letters, unexplained long numbers. Any hit blocks the call (fail closed). |
| Raw text sent by a coding mistake | The gateway takes only a `CleanText` made by `privacy/`; anything else raises. No network library outside `gateway/`. |
| Wrong model for the level | `config/policy.yaml`: RESTRICTED goes only to a local model; the local URL must resolve to this machine or a private network; no fallback to another zone. |
| Prompt injection in a document | Phrase guard blocks the call and warns; the LLM has no tools; the document is marked as data; each answer must appear in the text sent, or it is dropped (a notice summary cannot be checked that way, so it is dropped if it holds an ID shape). |
| A document that prints its own `<PERSON_1>` | Text is neutralised first, so the only tokens are the service's own. |
| The LLM invents a value | Grounding check, then `needs_review` on every LLM-filled field. |
| Logs leak values | Only codes and counts are logged; exception messages never pass on (they may quote the document). |
| Stolen database or disk | Everything personal is sealed; per-document keys sealed by a master key from the environment. That holds only if `.env` is kept off that disk; production would use a KMS. |
| A viewer reads originals | Role check before lookup; rehydrate needs the privileged key. |
| A hostile file (PDF bomb, huge image) | Size limits, a sandboxed reader with time and memory limits, page limits. |
| Kept too long | Retention sweep deletes originals and vault entries on time; erasure destroys the key first. |
| The demo LLM keeps prompts on disk | Off by default (`PADPP_DEMO_LLM=1`). It keeps only prompts that passed cleaning and the final scan, the file is emptied at each start, and erasure does not reach it: for the synthetic samples only. |

Residual risk: a short, unusual ID that no layer recognises and that has fewer than six digits can
pass. So can some unusual spellings of an ID that neither the detectors nor the final scan
recognise: a PAN with a space between every character ("A B C D E 1 2 3 4 F"), an email written
with [at] and [dot], an account number printed in two-digit groups, and an Aadhaar or phone number
written out in words. Every Aadhaar spelling I tried was caught by the detector, the safety net
and the final scan: groups of 4-4-4 or none, line breaks, digit by digit, Devanagari and
full-width digits, OCR letters, and any dash (hyphen, en dash, Unicode hyphen, minus), soft hyphen
or zero-width break between the groups (`values/separators.py`; the last three failed before the
fix of 16 Dec). Collapsing single-letter spacing before the scan is the next fix. Fields filled
by an LLM are always flagged for review.

## 4. DPDP Act 2023 and Aadhaar

- **Purpose limitation:** an LLM is asked only for the missing fields, and only the sections of
  text that can hold them are sent.
- **Data minimisation:** the LLM gets tokens, never Aadhaar; output shows masks; the vault keeps
  Aadhaar only masked (last four digits).
- **Storage limitation:** originals expire after 24 hours and vault entries after 30 days by
  default; a sweep enforces it. The result itself (masks, an Aadhaar's last four digits, dates,
  boundaries) and the keyed ID fingerprints are kept until erasure is requested. A retention
  period for results is future work.
- **Erasure:** `DELETE /documents/{id}` and `POST /erasure-requests` (find every document holding
  an ID through keyed fingerprints, without storing the ID itself). The document's key is
  destroyed first.
- **Aadhaar:** the Aadhaar Act and UIDAI's rules restrict storing and displaying full Aadhaar
  numbers. PADPP never shows or sends a full number and never stores one in the vault.

This is engineering alignment with the principles, not legal advice.

## 5. Performance and scale

Measured on my Mac (48 GB; benchmarks/results/, 15 Dec 2026): RapidOCR 0.66 s per page; the chosen
detectors (GLiNER + Chitragupta) 1.33 s per page of text. So a 5-page scanned deed needs roughly
**10 s of CPU** (5 x 2 s) for OCR and detection, plus a local LLM call if fields are missing.
**Measured end to end** (evaluation/REPORT.md, 16 Dec 2026, median of 10): the 5-page scanned
deed takes **10.3 s** (4.1 s reading with OCR, 6.1 s finding personal data); a digital bill
1.5 s, a scanned bill 2.4 s, a 3-page deed 3.7 s, a notice 1.4 s (4.3 s with the LLM summary), a
spreadsheet 5.2 s. The bottlenecks are OCR and the NER models; rules, classification and the
gateway take milliseconds. One worker does about 6 five-page scans a minute, about 350 an hour
(more for shorter documents).

1 million documents a month is about 23 a minute on average. At ~10 s each that is about 4 busy
CPU workers on average; plan for 4-5x at peaks, so ~20 workers. **Memory is the other limit:**
a worker holds about 6 GB of detector models, plus about 1 GB while OCR reads a page (1.05 GB
measured for an ordinary page), so about 7 GB per worker and about 140 GB for 20. Unless that is
acceptable, NER and OCR become shared services that many light workers call. Changes for that
scale: PostgreSQL for the queue and results (`SELECT ... FOR UPDATE SKIP LOCKED`), object storage
for originals, keys in a KMS, workers as separate containers scaled on queue depth, GPU for OCR
and NER if cost allows, and the LLM only for gaps.

**Cost:** a complete bill makes no LLM call (a test checks this). A document makes **at most one
LLM call**, for its missing fields only (or, for a notice, its summary), and the call sends only
the sections that can hold them. Measured in the evaluation with a local model (REPORT.md): 12
calls were sent in 81 documents, **511 input tokens and 289 output tokens per call sent**. So:

per-document cost = (share of documents that call) x (511 x input price + 289 x output price)

At an illustrative USD 0.15 per million input tokens and 0.60 per million output, that is about
USD 0.00025 per document that calls, and nothing for one the rules complete; spread over those 81
documents, about USD 0.00004 each. Notices call every time (for the summary), so a mix with many
notices costs more than that average. A local model has no fee per token, only the machine.
`evaluation/run.py --price-in X --price-out Y` computes the cost from the tokens measured in a run.

## 6. Trade-offs, and what I would do with more time

- **Rules first** keeps cost and risk low but needs config for each new layout. With more time: a
  layout-agnostic key-value extractor tried before the LLM.
- **Hide anything any layer finds** over-hides a few harmless words (4.2% in the benchmark). That
  costs fields, never privacy.
- **A deed hides more than the brief marks sensitive, on purpose.** The price, stamp duty and fee
  are tokens because duty and fee are a fixed share of the price and give it away. The village,
  taluk and district are tokens because, with the survey number, they point to one plot and so to
  its owner. Area and unit are one kind (`EXTENT`), so "Sq. Ft." is hidden with the number: a
  side effect, not a choice. The sub-registrar's office is a public office and is shown, even when
  it carries the taluk's name. A privileged caller gets every value back (`?rehydrate=true`).
- **Keyword classification** is explainable and never sends raw text, but a new type needs
  keywords. On 20 documents written by an agent that never saw the keywords (`samples/unseen/`)
  it typed 17 right. The 3 misses all went stricter: a garbled scan and a terse SMS bill went to
  `UNKNOWN`, and a tariff order was read as a bill. The brief would allow a local model to
  classify. I kept a stricter rule, that no model, local or external, sees raw text. So a model
  classifier would need cleaning to run before classification. With more time: a small local
  classifier on cleaned text, asked only when the keyword score is low.
- **Two NER models** cost memory (about 6 GB together) for a large gain in names found. A smaller
  machine would keep only Chitragupta.
- The hardening (sandboxed PDF reading, bomb limits) went beyond the brief; it took time that an
  end-to-end evaluation and image-level redaction did not get.
- More time: image redaction of scans, a review queue UI, more board layouts.
- **Regional languages.** Today OCR is English only, and the keyword lists, labels and injection
  phrases are English, so a document in Tamil or Hindi alone is `UNKNOWN`, hence `RESTRICTED`:
  nothing is read or sent (safe, checked with fake files). A bilingual bill with English labels
  works. The plan: detect the script per page; a pinned RapidOCR recognition model per script
  (it read Tamil, Telugu, Hindi and Marathi in the benchmark, with weak numbers); a
  `config/languages/<code>.yaml` for labels, keywords, number words and injection phrases;
  and a check that the name models handle the script (the scan already reads Indic digits and
  signs).
- Other kinds today (README): rental agreements and water or gas invoices are `UNKNOWN`, gift
  deeds `SALE_DEED`, an encumbrance certificate `UNKNOWN`; HTML and multi-page TIFF are read.
- **Upgrade path, classification:** when the keyword score is low, ask a local model to classify
  the cleaned text (never raw), instead of going straight to UNKNOWN. UNKNOWN stays the answer
  when the model is unsure too.
- **Upgrade path, injection:** replace the phrase list with a small trained classifier for
  hidden instructions, run locally on the cleaned text. The other guards (no tools, data marks,
  grounding) stay.

## 7. Known limits

Found in the run on the Mac with the models (16 Dec 2026). The first three are fail-safe: each one
hides too much or blocks an LLM call, and none lets a personal value through. A fourth, one person
written two ways getting two tokens (PII-3), was a real fault and is fixed (a title such as "Thiru."
no longer counts when names are compared).

- **The tariff hidden inside an address (BESCOM bills).** Both name models tag a three-line
  "address" that crosses the bill's columns and takes in the tariff cell, so the LLM cannot see
  "LT-1" and the field stays empty when the rules miss it. This is the one expected failure
  (strict `xfail`) of the suite. Because that test carries the GW-4 tag, `--requirements` shows
  GW-4 as "NOT CHECKED"; its three checking tests pass.
- **A meter-reading date read as a date of birth (BESCOM).** Chitragupta sometimes tags the start
  of a reading date ("17-06-") as a date of birth. The rest of the date then looks like an
  unexplained number, and the final scan blocks the call.
- **A name that runs into the next label.** A name model's person can run over a line break into
  the next label ("<name> Ward"). If that label is also a field's name, the final scan matches it
  in the field list and blocks the call. "Ward" can be a surname, so it is not cut off.
- **Spreadsheets.** A personal column's cells follow `config/redaction.yaml` for their kind and the
  level, as a bill's fields do, and the originals are in the vault, so `?rehydrate=true` restores
  them (an Aadhaar as its last four digits). Only the first sheet is read (a warning says so).
  Without the detectors a text cell is blanked; a personal column is still a token or a mask.
- **Tests.** The tests that need the detector models skip, with a reason, without them. The
  GW-4, GW-7, OBS-2, COST-1 and EXT-1 tests ask the LLM for a field that the final scan does not
  block (the BESCOM energy charge, the receipt's tax paid), not for the tariff. Models for the
  tests, and for `scripts/prove_fix.py` in its separate copy of the repo, are found through
  `PADPP_MODELS_FOLDER`.

## 8. Rules the code enforces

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

The privacy checks overlap on purpose, so one can hide that another is broken. Each check has
its own test that fails when only that check is removed (`scripts/prove_checks.py`,
`prove_checks_task11.py` for cleaning and `prove_checks_task12.py` for the gateway, and
`scripts/check_removed_checks.py` for the reading of scans; "task11" and "task12" are only the
build steps that made them).
