# PADPP design

Why each choice below was made, and what lost, is in [DECISIONS.md](DECISIONS.md).

## 1. Architecture

The brief's steps, in the order the code runs them. Validation runs twice: on what the rules read,
and again after an LLM fills a gap. Only the green door leads out of the trusted zone, and only
cleaned text passes it.

```mermaid
flowchart TD
    client([Client]) -->|"POST /documents"| api["<b>api/</b><br/>key check · kind from the bytes · size limit"]
    api --> original[("<b>storage/</b><br/>original, sealed with<br/>the document's own key")]
    api --> worker["<b>worker.py</b><br/>queue in SQLite · retries · time limit"]

    subgraph trusted["TRUSTED ZONE: raw personal data exists only here"]
        direction TB
        s1["<b>1 · ingestion</b> · readers/<br/>PDF text in a sandbox · RapidOCR · DOCX · HTML · tables"]
        s2["<b>2 · classification</b> · classify/<br/>keyword scores → type · UNKNOWN → RESTRICTED<br/>(a local model may suggest a type,<br/>or name its kind: GENERIC)"]
        s3["<b>3 · extraction</b> · doctypes/<br/>rules per type · one YAML file per board"]
        s4["<b>4 · validation</b> · doctypes/<br/>units vs readings · total vs parts · price in words"]
        s5["<b>5 · redaction</b> · privacy/<br/>ID rules · context · GLiNER · Chitragupta · safety net<br/>→ tokens, masks or removal → CleanText"]
        vault[("<b>vault</b><br/>originals, encrypted<br/>per document · 30 days")]
        s1 --> s2 --> s3 --> s4 --> s5
        s5 --> vault
    end

    worker --> s1

    subgraph door["6 · LLM GATEWAY: the only way out"]
        gate["<b>gateway/</b><br/>policy by level → injection guard → final scan of the prompt<br/>any doubt: blocked, and the block is logged"]
    end

    s5 ==>|"CleanText only"| gate
    gate -->|"every level but RESTRICTED"| ext["<b>External model</b><br/>cleaned text · raw only if public"]
    gate -->|"any level · the only one for RESTRICTED"| loc["<b>Local model</b><br/>Splash · Ollama · vLLM"]
    gate -.-|"until a model is set up"| mock["mock: sends nothing"]

    ext --> grounded["answers checked: in the text sent<br/>(a summary: no ID shape · a type: from the list)<br/>→ merged → validation runs again"]
    loc --> grounded
    grounded --> results[("<b>7 · storage/</b><br/>results with tokens and masks<br/>audit row for every call")]
    results -->|"GET /documents/{id}"| client
    vault -.->|"?rehydrate=true · privileged key only"| client

    classDef inside fill:#fff4e5,stroke:#b26a00,color:#000
    classDef outside fill:#fde2e2,stroke:#c0392b,color:#000
    classDef safe fill:#e3f2e1,stroke:#2e7d32,color:#000
    class s1,s2,s3,s4,s5,vault inside
    class ext outside
    class gate,grounded,results safe
    style trusted fill:#fffaf2,stroke:#b26a00
    style door fill:#f1f8f0,stroke:#2e7d32
```

Each box is a package with one job. `doctypes/` cannot import privacy, gateway, storage or api;
only `gateway/` may import a network library (a test enforces both). A new document type is a
folder in `doctypes/` with its fields, rules and floor sensitivity, plus keywords in
`config/languages/en.yaml`. Its handler inherits `doctypes.base.Handler`, which gives every optional
part (a summary, public values, kinds that raise the level) a default that does least; a handler
that lacks one stops the service at start, and a name close to one fails a test; a test adds a property-tax receipt this way (EXT-1).

## 2. Where personal data is, and where it is not

| Place | Personal data? | How it is protected |
|---|---|---|
| Upload in memory | Yes | Never logged; size and type checked first |
| Original file on disk | Yes | AES-256-GCM with a per-document key; deleted after 24 h (configurable) |
| Worker memory while reading | Yes | Separate process for PDF parsing; errors carry codes only, never messages |
| Cleaned text, prompts | **No** | Tokens (`<PERSON_1>`), masks or removal per `config/redaction.yaml`; pre-send scan |
| External LLM | **No** | Cleaned text only; RESTRICTED documents never go there |
| Local LLM | **No** (cleaned) | Same cleaned text; stays on the machine |
| Results in the database | Masked only | Tokens and masks: a PAN or phone mask, an Aadhaar's last four digits, dates and boundaries. A name the detectors find inside a notice's title or authority or a deed's boundary is a token; with no detectors running, a boundary is null. A spreadsheet's personal cells are tokens or masks, as for any field. **Kept until erasure is requested**, or for `PADPP_KEEP_RESULTS_DAYS` days if that is set (off by default) |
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
| Kept too long | Retention sweep deletes originals and vault entries on time, and whole documents after `PADPP_KEEP_RESULTS_DAYS` if set; erasure destroys the key first. |
| The demo LLM keeps prompts on disk | Off by default (`PADPP_DEMO_LLM=1`). It keeps only prompts that passed cleaning and the final scan, the file is emptied at each start, and erasure does not reach it: for the synthetic samples only. |

Residual risk: a short, unusual ID that no layer recognises and that has fewer than six digits can
pass. So can some unusual spellings of an ID that neither the detectors nor the final scan
recognise: an email written with [at] and [dot], an account number printed in two-digit groups,
an Aadhaar or phone number written out in words, and a PAN split by commas or bars. A PAN
spaced one character to a box, whole or in part ("A B C D E 1 2 3 4 F", "ABCDE 1 2 3 4 F",
with spaces or tabs), is missed by the detectors, but the final scan knows those shapes, so the
call is blocked. Every Aadhaar spelling I tried was caught by the detector, the safety net and
the final scan: groups of 4-4-4 or none, line breaks, digit by digit, Devanagari and
full-width digits, OCR letters, and any dash (hyphen, en dash, Unicode hyphen, minus), soft hyphen
or zero-width break between the groups (`values/separators.py`; the last three failed before the
fix of 16 Dec). Fields filled by an LLM are always flagged for review.

## 4. DPDP Act 2023 and Aadhaar

- **Purpose limitation:** an LLM is asked only for the missing fields, and only the sections of
  text that can hold them are sent.
- **Data minimisation:** the LLM gets tokens, never Aadhaar; output shows masks; the vault keeps
  Aadhaar only masked (last four digits).
- **Storage limitation:** originals expire after 24 hours and vault entries after 30 days by
  default; a sweep enforces it. The result itself (masks, an Aadhaar's last four digits, dates,
  boundaries) and the keyed ID fingerprints are kept until erasure is requested, or, if
  `PADPP_KEEP_RESULTS_DAYS` is set, the whole document is erased that many days after upload
  (once its job has ended, and at most 100 a sweep).
  It is off by default: the right period depends on what the results are used for, which the
  operator knows and the brief does not say.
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
- **A deed hides more than the brief marks**: price, fees and places give away the property and
  its owner. A privileged caller gets every value back (reasons in DECISIONS.md).
- **Keyword classification** is explainable and never sends raw text, but a new type needs
  keywords. It typed 17 of 20 unseen documents right, every miss stricter. A local model, when one
  is set up, may suggest a type for an `UNKNOWN` document, or name a kind and fields of its own
  (`GENERIC`, generic.py); either way it stays `RESTRICTED`. A `GENERIC` document's values are
  all hidden from viewers, because no rule knows which of its fields are personal, and the finder
  checks the kind and the field names, which viewers see as they are.
- **Two NER models** cost memory (about 6 GB together) for a large gain in names found. A smaller
  machine would keep only Chitragupta.
- The hardening (sandboxed PDF reading, bomb limits) went beyond the brief; it took time that an
  end-to-end evaluation and image-level redaction did not get.
- More time: image redaction of scans, a review queue UI, more board layouts.
- **Regional languages.** Today OCR is English only, and the keyword lists, labels and injection
  phrases are English, so a document in Tamil or Hindi alone is `UNKNOWN`, hence `RESTRICTED`:
  nothing is read, and no external model sees it (checked with fake files). A bilingual bill with English labels
  works. The plan: detect the script per page; a pinned RapidOCR recognition model per script
  (it read Tamil, Telugu, Hindi and Marathi in the benchmark, with weak numbers); a
  `config/languages/<code>.yaml` for labels, keywords, number words and injection phrases;
  and a check that the name models handle the script (the scan already reads Indic digits and
  signs).
- **Upgrade path, injection:** replace the phrase list with a small trained classifier for
  hidden instructions, run locally on the cleaned text. The other guards (no tools, data marks,
  grounding) stay.

## 7. Known limits

This is the one full list; README.md and docs/results.md point here.

**Accuracy**
- Measured on synthetic documents from the generator the rules were written for, on bills in
  layouts the rules never saw (`samples/layouts/` test bills: 58 of 85 fields, rules only; the
  held-out bill: 14 of 17) and on 20 unseen documents for classification (17 typed right). Real
  documents from other printers are not measured.
- On unfamiliar bill layouts the rules miss about a third of the fields. A CESC-style bill gets only 5 of
  17. An LLM is asked for the missing ones; its effect on these bills is not yet measured.
- Addresses are the weakest kind: 63.8% hidden in the detector benchmark's varied texts. In the
  5-page scanned deed the buyers' addresses are wrong in 8 of 10 documents (evaluation/REPORT.md).
- Two board files (BESCOM, TANGEDCO); other boards' bills are read with common labels (above).
  On a notice in other wordings, the reference number or issuing authority can be missed.

**Privacy: what can still get through** (see §3 for the guards)
- An ID spelled unusually: an email with [at] and [dot], an account number in two-digit groups,
  an Aadhaar or phone number written in words, or a short unusual ID with fewer than six digits.
  A PAN spaced one character to a box is stopped only by the final scan; one split by commas or
  bars is not stopped.
- The injection guard is an English phrase list. Three other guards back it up: the LLM has no
  tools, the document is marked as data, and each answer must be in the text sent.
- Masked results (a PAN or phone mask, an Aadhaar's last four digits) are kept until erasure
  unless the operator sets `PADPP_KEEP_RESULTS_DAYS`; there is no default period.

**Fail-safe: too much is hidden, nothing leaks** (found in the run with the models, 16 Dec 2026)
- **The tariff inside a BESCOM address.** Both name models tag a three-line "address" that takes in
  the tariff cell, so the LLM cannot see "LT-1". This is the strict `xfail` of the requirement
  tests, so `--requirements` shows GW-4 as "KNOWN LIMIT"; GW-4's three checking tests pass.
- **A meter-reading date read as a date of birth (BESCOM).** Chitragupta can tag "17-06-" as a date
  of birth; the rest of the date then looks like an unexplained number and the final scan blocks
  the call.
- **A name that runs into the next label** ("<name> Ward"). If the label is also a field's name the
  final scan blocks the call. "Ward" can be a surname, so it is not cut off.
- A deed hides more than the brief marks (price, fees, places), on purpose (§6).

**Scope**
- English only: OCR, keywords and labels. A regional-language-only document is `UNKNOWN` and
  `RESTRICTED`. Rental agreements, encumbrance certificates and water or gas bills are `UNKNOWN`
  without a local model and `GENERIC` with one. A gift deed is read as a sale deed unless a local
  model says plainly that it is not one, which moves it to `GENERIC`.
- A spreadsheet's first sheet only (a warning says so). Without the detectors a text cell is
  blanked; a personal column is still a token or a mask.
- No image-level redaction of scans (a bonus). No native Anthropic provider; any
  OpenAI-compatible server works. SQLite and local files, for one machine (§5 for scale).
