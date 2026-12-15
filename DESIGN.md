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
| Results in the database | No | Tokens and masks |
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
pass. Fields filled by an LLM are always flagged for review.

## 4. DPDP Act 2023 and Aadhaar

- **Purpose limitation:** an LLM is asked only for the missing fields, and only the sections of
  text that can hold them are sent.
- **Data minimisation:** the LLM gets tokens, never Aadhaar; output shows masks; the vault keeps
  Aadhaar only masked (last four digits).
- **Storage limitation:** originals expire after 24 hours and vault entries after 30 days by
  default; a sweep enforces it.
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
**This is an estimate from component benchmarks, not an end-to-end measurement.** The bottlenecks
are OCR and the NER models; rules, cleaning and the gateway take milliseconds.

1 million documents a month is about 23 a minute on average. At ~10 s each that is about 4 busy
CPU workers on average; plan for 4-5x at peaks, so ~20 workers. Changes for that scale:
PostgreSQL for the queue and results (`SELECT ... FOR UPDATE SKIP LOCKED`), object storage for
originals, keys in a KMS, workers as separate containers scaled on queue depth, GPU for OCR and
NER if cost allows, and the LLM only for gaps.

**Cost:** a complete bill makes no LLM call (a test checks this). A call sends only the relevant
sections. Per-document cost = calls x (input tokens x price in + output tokens x price out);
`evaluation/run.py --price-in X --price-out Y` computes it from measured tokens. Not yet measured.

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
