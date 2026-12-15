# PADPP design

## 1. Architecture

```
 client ──POST /documents──> api/ ──> storage/ (original sealed with the document's key)
                                │
                                v
                         worker.py (queue in SQLite, retries, time limit)
                                │
 ┌──────────────────────── pipeline.py ─────────── TRUSTED ZONE ─────────────────────────┐
 │ ingestion    readers/    PDF text (sandboxed process), RapidOCR for scans, DOCX, tables │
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
                     answer must appear in the text sent -> merged -> checks run again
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
| Results in the database | Masked only | Tokens and masks: a PAN or phone mask, an Aadhaar's last four digits, dates and boundaries. **Kept until erasure is requested**; no retention period yet |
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
| Prompt injection in a document | Phrase guard blocks the call and warns; the LLM has no tools; the document is marked as data; each answer must appear in the text sent, or it is dropped. |
| A document that prints its own `<PERSON_1>` | Text is neutralised first, so only our tokens are ours. |
| The LLM invents a value | Grounding check, then `needs_review` on every LLM-filled field. |
| Logs leak values | Only codes and counts are logged; exception messages never pass on (they may quote the document). |
| Stolen database or disk | Everything personal is sealed; per-document keys sealed by a master key from the environment. |
| A viewer reads originals | Role check before lookup; rehydrate needs the privileged key. |
| A hostile file (PDF bomb, huge image) | Size limits, a sandboxed reader with time and memory limits, page limits. |
| Kept too long | Retention sweep deletes originals and vault entries on time; erasure destroys the key first. |

Residual risk: a short, unusual ID that no layer recognises and that has fewer than six digits can
pass. So can some unusual spellings of an ID that neither the detectors nor the final scan
recognise: a PAN with a space between every character ("A B C D E 1 2 3 4 F"), an email written
with [at] and [dot], an account number printed in two-digit groups, and an Aadhaar or phone number
written out in words. Every Aadhaar spelling we tried was caught (4-4-4, line breaks, digit by
digit, Devanagari and full-width digits, OCR letters). Collapsing single-letter spacing before the
scan is the next fix. Fields filled by an LLM are always flagged for review.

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

Measured on Nish's Mac (benchmarks/results/, 15 Dec 2026): RapidOCR 0.66 s per page; the chosen
detectors (GLiNER + Chitragupta) 1.33 s per page of text. So a 5-page scanned deed needs roughly
**10 s of CPU** (5 x 2 s) for OCR and detection, plus a local LLM call if fields are missing.
**Measured end to end** (evaluation/REPORT.md, 16 Dec 2026, median of 10): the 5-page scanned
deed takes **10.3 s** (4.2 s reading with OCR, 6.1 s finding personal data); a digital bill
1.5 s, a scanned bill 2.5 s, a 3-page deed 3.7 s, a notice 0.9 s. The bottlenecks are OCR and
the NER models; rules, classification and the gateway take milliseconds.

1 million documents a month is about 23 a minute on average. At ~10 s each that is about 4 busy
CPU workers on average; plan for 4-5x at peaks, so ~20 workers. Changes for that scale:
PostgreSQL for the queue and results (`SELECT ... FOR UPDATE SKIP LOCKED`), object storage for
originals, keys in a KMS, workers as separate containers scaled on queue depth, GPU for OCR and
NER if cost allows, and the LLM only for gaps.

**Cost:** a complete bill makes no LLM call (a test checks this). A document makes **at most one
LLM call**, for its missing fields only, and the call sends only the sections that can hold them.
Measured prompt sizes (red-team pass, 15 Dec 2026): a bill 3,700 to 4,300 characters, a deed 900
to 1,900, a notice 2,000. That is **about 1,000 to 1,200 input tokens** per call, and a few dozen
output tokens (a JSON object with the asked fields). So:

per-document cost = (share of documents with a gap) x (1,000 to 1,200 x input price + ~50 x output price)

At an illustrative USD 0.15 per million input tokens and 0.60 per million output, that is about
USD 0.0002 per document that calls, and nothing for one the rules complete. A local model has no
fee per token, only the machine. `evaluation/run.py --price-in X --price-out Y` computes the cost
from the tokens measured in a run.

## 6. Trade-offs, and what I would do with more time

- **Rules first** keeps cost and risk low but needs config for each new layout. With more time: a
  layout-agnostic key-value extractor tried before the LLM.
- **Hide anything any layer finds** over-hides a few harmless words (4.2% in the benchmark). That
  costs fields, never privacy.
- **Keyword classification** is explainable and never sends raw text, but a new type needs
  keywords. With more time: a small local classifier on cleaned text.
- **Two NER models** cost memory (about 6 GB together) for a large gain in names found. A smaller
  machine would keep only Chitragupta.
- The hardening (sandboxed PDF reading, bomb limits) went beyond the brief; it took time that an
  end-to-end evaluation and image-level redaction did not get.
- More time: image redaction of scans, a review queue UI, more board layouts, regional-language
  OCR (RapidOCR reads Tamil, Telugu, Hindi and Marathi in the benchmark; the language words are a
  config file).
- **Upgrade path, classification:** when the keyword score is low, ask a local model to classify
  the cleaned text (never raw), instead of going straight to UNKNOWN. UNKNOWN stays the answer
  when the model is unsure too.
- **Upgrade path, injection:** replace the phrase list with a small trained classifier for
  hidden instructions, run locally on the cleaned text. The other guards (no tools, data marks,
  grounding) stay.

## 7. Known limits

Found in the run on the Mac with the models (16 Dec 2026). The first four are fail-safe: each one
hides too much or blocks an LLM call, and none lets a personal value through.

- **The tariff hidden inside an address (BESCOM bills).** Both name models tag a three-line
  "address" that crosses the bill's columns and takes in the tariff cell, so the LLM cannot see
  "LT-1" and the field stays empty when the rules miss it.
- **A meter-reading date read as a date of birth (BESCOM).** Chitragupta sometimes tags the start
  of a reading date ("17-06-") as a date of birth. The rest of the date then looks like an
  unexplained number, and the final scan blocks the call.
- **A name that runs into the next label.** A name model's person can run over a line break into
  the next label ("<name> Ward"). If that label is also a field's name, the final scan matches it
  in the field list and blocks the call. "Ward" can be a surname, so it is not cut off.
- **One person, two tokens (PII-3).** "S. Manimaran" and "MANIMARAN S" in the same deed get two
  different tokens. The LLM sees two people where there is one. Nothing leaks, but the link
  between them is lost.
- **A flaky test.** `test_no_personal_value_in_logs_or_storage_without_the_models[deed_simple]`
  fails about one run in six. The leak check reads the SQLite file as bytes, and a hex prompt
  hash ending in "31" next to a random document id starting with "H" reads as the plot number
  "31-H". A chance match, not a leak.
- **Test-side bugs, not service bugs.** The metrics test (OBS-2) crashes in its own helper,
  which opens the deliberately damaged PDF before uploading it. Two scan cases of the no-model
  sweep run without OCR instead of being skipped, because the skip checks the real models folder
  and not the empty one the test gives the service. The integration tests set no models folder,
  so they cannot be used by `scripts/prove_fix.py` in its separate copy of the repo.

## 8. Rules the code enforces

Six rules hold everywhere in the code. Each is checked by a test or a guard, named here.

1. **No real person's document or details** in the repo, a test, a benchmark or a sample. Every
   document is made by `synthetic/`, and `tests/test_synthetic.py` checks every generated ID
   against the made-up shapes in `docs/test-data.md` (for example, every phone is 90000 000xx).
2. **No personal value, file name or exception message** in a log, warning, error reply or temp
   file. Errors carry codes only. The OBS-1 tests check every log line, and
   `tests/integration/test_full_sweep.py` checks the log and every stored file.
3. **No network library in `src/padpp/` outside `src/padpp/gateway/`**, except
   `src/padpp/setup_models.py`, which fetches the models. Checked by GW-1 in
   `tests/acceptance/test_gateway.py` and by `tests/test_no_hidden_imports.py`.
4. **The gateway never gets raw text.** It takes only a `CleanText`, which only `privacy/` can
   make, and raises `TypeError` for anything else (`tests/gateway/test_gateway.py`).
5. **`src/padpp/doctypes/` never imports `privacy`, `gateway`, `storage` or `api`**, so a new
   document type cannot reach personal data or the network by mistake
   (`tests/test_boundaries.py`).
6. **No secret and no `.env` in the repo.** `.env` is in `.gitignore`; the SEC-1 tests check
   that no secret is committed and that the service will not start with a key missing.

The privacy checks overlap on purpose, so one can hide that another is broken. Each check has
its own test that fails when only that check is removed (`scripts/check_removed_checks.py` does
this for the reading of scans).
