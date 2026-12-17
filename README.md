# PADPP: a privacy-aware document parser

A service that reads Indian electricity bills, sale deeds, spreadsheets and public notices,
returns structured JSON, and **hides personal data before any of it reaches an LLM**. The
originals are kept encrypted, and only a privileged caller can restore them.

```mermaid
flowchart LR
    doc([Document]) --> read[Read] --> kind[Classify] --> rules["Extract<br/>and check"] --> hide["Hide personal<br/>data"]
    hide --> result[("Result:<br/>tokens and masks")]
    hide --> vault[("Encrypted<br/>vault")]
    hide ==>|"cleaned text: missing fields,<br/>a notice's summary"| gate{{"LLM gateway<br/>final scan, fails closed"}}
    gate --> llm["Local or<br/>external LLM"]
    llm -->|"answers checked"| result
    vault -.->|"privileged key only"| back([Originals back])

    classDef inside fill:#fff4e5,stroke:#b26a00,color:#000
    classDef safe fill:#e3f2e1,stroke:#2e7d32,color:#000
    classDef outside fill:#fde2e2,stroke:#c0392b,color:#000
    class read,kind,rules,hide,vault inside
    class gate,result safe
    class llm outside
```

Orange: raw personal data may be there. Green: only tokens and masks. Red: a model, which gets
only cleaned text (or a public notice as written, once nothing personal is found in it). The full
diagram is in [DESIGN.md](DESIGN.md).

- Design, threat model, scale and trade-offs: [DESIGN.md](DESIGN.md)
- Why each choice was made, and what lost: [DECISIONS.md](DECISIONS.md)
- The measured results: [docs/results.md](docs/results.md)
- How it began, as a take-home assignment, and what was handed in: [docs/history.md](docs/history.md)
- Every requirement and the test that proves it: [docs/requirements.md](docs/requirements.md)

All documents in this repository are synthetic, made by `synthetic/`. No real person's data is
used anywhere.

Names used below:
- **GLiNER** and **Chitragupta** are the two small name-finding models (NER) that run on this
  machine and find people, addresses and IDs. GLiNER is a general one. Chitragupta is made for
  personal data in Indian text.
- **RapidOCR** reads scanned pages and images.
- **Splash** is a local LLM server for Apple silicon. I used it to run Qwen for the evaluation.
  It is optional.

## Run it

Needs Python 3.13 and [uv](https://docs.astral.sh/uv/). One command:

```sh
uv run padpp
```

The first start:
- makes a `.env` with random keys (it is in `.gitignore`; never commit it);
- **downloads about 3.8 GB of models into `models/`, once.** It needs to reach
  **huggingface.co** (GLiNER and Chitragupta) and **modelscope.cn** (the RapidOCR files). The log
  prints a `model_fetch_started` line and then a `model_ready` line for each model. If a download
  fails, `model_fetch_failed` names the model, the site and the kind of error;
- listens on http://127.0.0.1:8080.

**Without the models** the service still starts, and a `model_missing` line says what each
missing model turns off:
- no detector models: every document is marked `pii_detection_unavailable` and **nothing is sent
  to any LLM**;
- no OCR models: **scanned PDFs and images fail** with `ocr_unavailable`. Digital PDFs,
  DOCX and spreadsheets still work.

**Memory:** about 6 to 7 GB of RAM with the models, most of it the two NER models. A smaller
machine could keep only Chitragupta (DESIGN.md §6). That is not the default, because every
result was measured with both.

**Platforms:** tested on macOS (Apple Silicon). The tests have also been run on Linux (x86-64)
without the detector models, and everything that does not need them passes. Windows is not
supported (the worker's time limit uses a Unix signal); WSL2 should work as Linux does. Every
push runs the fast tests on Linux (`.github/workflows/checks.yml`).

### The LLM

**By default the LLM is a mock that sends nothing anywhere and answers nothing.** The rules
fill the fields. To use real models, set these in `.env` (any server that speaks the OpenAI
chat API):

```sh
# A model on this machine (Splash, Ollama, vLLM, LM Studio). RESTRICTED documents use only this.
PADPP_LOCAL_LLM_URL=http://127.0.0.1:8000/v1
PADPP_LOCAL_LLM_MODEL=<model name>
# An external model (OpenAI, Azure OpenAI...). Gets cleaned text only.
PADPP_EXTERNAL_LLM_URL=https://api.openai.com/v1
PADPP_EXTERNAL_LLM_MODEL=<model name>
PADPP_EXTERNAL_LLM_KEY=<key>
```

The service refuses to start if the "local" URL is not on this machine or a private network.

## Use it

The first start made `.env` with five random values: two secrets for encryption and three keys,
sent as `X-API-Key`. The **viewer** key can upload and read, the **privileged** key can also
restore originals, and the **admin** key can erase. Set them from `.env` first:

```sh
set -a; . ./.env; set +a
VIEWER=$PADPP_VIEWER_KEY PRIVILEGED=$PADPP_PRIVILEGED_KEY ADMIN=$PADPP_ADMIN_KEY
```

```sh
# Upload: returns at once (202); processing is asynchronous.
curl -H "X-API-Key: $VIEWER" -F file=@samples/bill_bescom.pdf localhost:8080/documents
# {"document_id":"hpk7bYdZrYCf8tZO5mz1_g","status":"queued"}

# Result, with personal values as tokens. Repeat until "status" is "completed" (a few seconds).
curl -H "X-API-Key: $VIEWER" localhost:8080/documents/hpk7bYdZrYCf8tZO5mz1_g
```

This is a real reply from a run with the models on 16 Dec 2026, for the synthetic
`samples/bill_bescom.pdf`, cut to a few of its 20 fields (`…`):

```json
{
  "document_id": "hpk7bYdZrYCf8tZO5mz1_g",
  "status": "completed",
  "document_type": "EB_BILL",
  "sensitivity_level": "CONFIDENTIAL",
  "extracted_fields": {
    "board_name": {"value": "BESCOM", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "consumer_number": {"value": "<CONSUMER_NO_1>", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "consumer_name": {"value": "<PERSON_1>", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "units_consumed": {"value": 104, "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "total_amount": {"value": "878.00", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "…": "…"
  },
  "warnings": [],
  "validation_errors": [],
  "processing_trace": [
    {"step": "read", "pages": 1, "unread_pages": 0, "ms": 304},
    {"step": "classify", "document_type": "EB_BILL", "confidence": 0.88, "ms": 1},
    {"step": "rules", "found": 20, "missing": 0, "ms": 5},
    {"step": "check", "issues": 0, "ms": 0},
    {"step": "clean", "tokens": 3,
     "hidden": {"GSTIN": 1, "CODE": 1, "CONSUMER_NO": 1, "NUMBER": 3, "PERSON": 2, "ADDRESS": 1, "METER_NO": 1, "IFSC": 1}, "ms": 1388},
    {"step": "llm", "used": false, "ms": 0}
  ]
}
```

The rules found all 20 fields, so no LLM was asked.

```sh
# Originals back: privileged key only. A viewer key gets 403.
curl -H "X-API-Key: $PRIVILEGED" "localhost:8080/documents/hpk7bYdZrYCf8tZO5mz1_g?rehydrate=true"
# 200; "consumer_name": {"value": "NAVPREET KAUR KHANGURA", ...}   (a synthetic name)

# Erase one document, or every document holding an ID (DPDP right to erasure).
curl -X DELETE -H "X-API-Key: $ADMIN" localhost:8080/documents/hpk7bYdZrYCf8tZO5mz1_g
# {"erased":1}
curl -X POST -H "X-API-Key: $ADMIN" -H "Content-Type: application/json" \
     -d '{"kind":"PAN","value":"ABCDE1234F"}' localhost:8080/erasure-requests
# {"erased":0}   (the number of documents erased)

curl localhost:8080/metrics     # counts only, no key needed, Prometheus format
curl localhost:8080/health      # {"status":"ok"}
```

Accepted files: PDF (digital and scanned), PNG/JPG, TIFF, DOCX, HTML (read as text; nothing is
fetched or run), CSV, XLSX and JSON. The kind is decided from the file's bytes, not its name.
Anything else gets `415 unsupported_type`.

### What confidence means

`confidence` is how far to trust that a value was **read** right (`src/padpp/confidence.py`).
A rule on digital text starts at 0.95. A rule on OCR text gets 0.90 × the OCR engine's word
score. An LLM's answer is held at 0.7 or less. A failed check (units against meter readings,
price in figures against words) multiplies it by 0.55. Below 0.6 a required field counts as
missing and the LLM is asked for it. Below 0.75 it gets `needs_review`. So on a clean digital
document most fields show 0.95: the rule matched and every check passed. `needs_review` can also
be about privacy rather than reading. When the detectors did not run, a deed's boundary is
withheld as `null` (keeping its 0.95), and is flagged because a name in it may have been missed.

## Watch the gateway

With the default mock nothing visible happens. The **demo LLM** is a mock that keeps each prompt
it is sent:

```sh
PADPP_DEMO_LLM=1 uv run padpp
curl -H "X-API-Key: $VIEWER" -F file=@samples/notice_circular.pdf localhost:8080/documents
cat data/demo_llm_prompts.jsonl      # each prompt sent, after cleaning and the final scan
sqlite3 -header -column data/padpp.db \
  "SELECT at, document_id, model, zone, policy, outcome, substr(prompt_hash,1,12) AS hash FROM llm_calls"
# 2026-12-16T06:27:12Z  B1X2tRWMN5Jcg-Y52yiKWw  demo  external  public_raw_text  not_found  1db2faa7f013
```

The notice is public, so once the detectors find nothing personal in it, its text goes out for a
summary. The prompt file is emptied at each start: use the demo with the synthetic samples only
(DESIGN.md §3). The audit table `llm_calls` has a row for every call, sent or blocked. It keeps
the prompt's SHA-256 hash, never the prompt, and a blocked call has no hash at all.
`samples/deed_injection.pdf` is warned `possible_injection` and never reaches the gateway. A bill
whose fields the rules all find makes no call. The proof that no personal value reaches an LLM
is the spy test `tests/integration/test_no_pii_reaches_llm.py`.

## Tests and evaluation

```sh
uv run pytest --fast -n 8           # about 1.5 minutes: skips the tests that load the NER models
uv run pytest                       # everything, with the models: about 16 minutes
uv run pytest --requirements        # the full run, then each line of docs/requirements.md and its status
uv run python -m evaluation.run --with-llm   # accuracy, PII recall, leaks, speed: rewrites evaluation/REPORT.md
```

Every push runs ruff and `pytest --fast` on Linux (`.github/workflows/checks.yml`).
No model is downloaded there, so the tests that need one skip with their reason.

`--fast` skips every test that loads the detector models, each with the reason. A skipped test
never counts towards a requirement, so `--requirements` needs the full run. The full run needs
the models (run `uv run padpp` once, then stop it: two copies of the models will not fit on a
small machine). `PADPP_MODELS_FOLDER` points the tests at another models folder.

**Linux:** the PDF-bomb and sandbox tests check how much memory a read takes. Linux keeps a
process's `ru_maxrss` across fork and exec, so a child started from a big test worker reported the
worker's peak, and 14 of these tests once failed there although every refusal was right. They now
read each process's own peak (`VmHWM` on Linux), and `tests/readers/test_memory_measure.py` checks
that this sees a real peak and ignores a parent's.

The measured results (tests, field accuracy, PII recall and precision, leaks, speed, documents
nobody tuned on) and how to read them with care are in [docs/results.md](docs/results.md) and
[evaluation/REPORT.md](evaluation/REPORT.md).

## Assumptions

- Two boards have a file of their own (BESCOM, TANGEDCO). A bill from another board is read
  with the common labels and its letterhead (about two thirds of fields, `samples/layouts/`), and
  a board file can be added in `config/boards/`.
- English documents. Another language is a file in `config/languages/`. A document only in a
  regional language is `UNKNOWN` and `RESTRICTED`: nothing is read, and no external model sees it.
- A deed is always RESTRICTED: only a local model may see it, and only cleaned.
- A public notice may go out as written only after the detectors find nothing personal in it.
- Documents the keyword scores don't recognise (rental agreements, water or gas invoices, an
  encumbrance certificate) are `UNKNOWN` and `RESTRICTED`, with no fields, when no local model is
  set up. With one, the model may suggest one of the types from cleaned text, or else name the
  document's kind and its fields itself: the type is `GENERIC`, with a `document_kind` field
  and the fields it named. Every `GENERIC` value is hidden from viewers (a privileged caller gets
  it back), the document is `RESTRICTED`, and every field is flagged for review. Any doubt (no
  kind, a reply out of shape, a value not in the text) leaves it `UNKNOWN`. No new type or
  template is written for these. When a type's rules leave required fields empty, the local
  model is also asked whether the document really is of that type; only a plain "no" moves it to
  `GENERIC` (a gift deed has a sale deed's words). Without a local model a gift deed is read as a
  sale deed.

## Known limitations

- Accuracy is measured on synthetic documents and on bills and documents written by agents that
  never saw the code, not on real ones. On bill layouts the rules never saw, they read about two
  thirds of the fields (`samples/layouts/`). Addresses are the weakest kind.
- Some unusual ID spellings (an ID in words, an email with [at], a PAN split by commas) pass
  every layer. A PAN spaced one letter to a box is stopped only by the final scan.
- English only; two board files; a spreadsheet's first sheet; no image-level redaction.
- The full list, with the fail-safe cases, is in [DESIGN.md §7](DESIGN.md).

PADPP began as a take-home assignment ([docs/brief.md](docs/brief.md)). The tag `submission` is
what was handed in; [docs/history.md](docs/history.md) lists what came after it.
