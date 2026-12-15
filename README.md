# PADPP: a privacy-aware document parser

A service that reads Indian electricity bills, sale deeds, spreadsheets and public notices,
returns structured JSON, and **hides personal data before any of it reaches an LLM**. The
originals are kept encrypted and can be restored only by a privileged caller.

- Design: [DESIGN.md](DESIGN.md)
- Walkthrough notes: [docs/EXPLAIN.md](docs/EXPLAIN.md)
- What was done and not done: [SUBMISSION.md](SUBMISSION.md)

All documents in this repository are synthetic, made by `synthetic/`. No real person's data is
used anywhere.

## Run it

Needs Python 3.13 and [uv](https://docs.astral.sh/uv/). One command:

```sh
uv run padpp
```

The first start:
- makes a `.env` with random keys (never commit it; it is in `.gitignore`);
- downloads the detector models (GLiNER, Chitragupta) and the OCR models (RapidOCR) into
  `models/`, once;
- listens on http://127.0.0.1:8080.

Without the models (no network), the service still runs, but marks every document
`pii_detection_unavailable` and **sends nothing to any LLM**.

There is no Docker file; the brief allows "a single documented command".

### The LLM

**By default the LLM is a mock that sends nothing anywhere and answers nothing.** Rules fill
the fields; the mock shows the gateway path. To use real models, set these in `.env`
(any server that speaks the OpenAI chat API):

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

Three keys in `.env`, sent as `X-API-Key`: viewer (upload, read), privileged (also restore
originals), admin (erase).

```sh
# Upload: returns at once; processing is asynchronous.
curl -H "X-API-Key: $VIEWER" -F file=@samples/bill_bescom.pdf localhost:8080/documents
# {"document_id":"17brtkGvCMZXpTEaNIyMPA","status":"queued"}

# Result, with personal values as tokens.
curl -H "X-API-Key: $VIEWER" localhost:8080/documents/17brtkGvCMZXpTEaNIyMPA
```

Real reply from a run on 15 Dec 2026, **without the detector models** (hence the warning), cut
to a few fields:

```json
{
  "document_id": "17brtkGvCMZXpTEaNIyMPA",
  "status": "completed",
  "document_type": "EB_BILL",
  "sensitivity_level": "CONFIDENTIAL",
  "extracted_fields": {
    "board_name": {"value": "BESCOM", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "consumer_number": {"value": "<CONSUMER_NO_1>", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "consumer_name": {"value": "<PERSON_1>", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "service_address": {"value": "<ADDRESS_1>", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "units_consumed": {"value": 104, "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "previous_reading": {"value": 3088, "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "current_reading": {"value": 3192, "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "tariff_category": {"value": "LT-1", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "total_amount": {"value": "878.00", "confidence": 0.95, "source": "deterministic", "needs_review": false}
  },
  "warnings": [{"code": "pii_detection_unavailable", "fields": []}],
  "validation_errors": [],
  "processing_trace": [
    {"step": "read", "pages": 1, "unread_pages": 0, "ms": 626},
    {"step": "classify", "document_type": "EB_BILL", "confidence": 0.88, "ms": 2},
    {"step": "rules", "found": 20, "missing": 0, "ms": 14},
    {"step": "check", "issues": 0, "ms": 1},
    {"step": "clean", "tokens": 3, "pii_detection": "unavailable",
     "hidden": {"GSTIN": 1, "CODE": 1, "CONSUMER_NO": 1, "NUMBER": 3, "PERSON": 1, "ADDRESS": 1, "METER_NO": 1, "IFSC": 1}, "ms": 22},
    {"step": "llm", "used": false, "ms": 0}
  ]
}
```

The rules found all 20 fields, so no LLM was asked.

```sh
# Originals back: privileged key only. A viewer key gets 403.
curl -H "X-API-Key: $PRIVILEGED" "localhost:8080/documents/17brtkGvCMZXpTEaNIyMPA?rehydrate=true"
# "consumer_name": {"value": "NAVPREET KAUR KHANGURA", ...}   (a synthetic name)

# Erase one document, or every document holding an ID (DPDP right to erasure).
curl -X DELETE -H "X-API-Key: $ADMIN" localhost:8080/documents/17brtkGvCMZXpTEaNIyMPA
curl -X POST -H "X-API-Key: $ADMIN" -H "Content-Type: application/json" \
     -d '{"kind":"PAN","value":"ABCDE1234F"}' localhost:8080/erasure-requests

# Counts for monitoring (no key, no personal data).
curl localhost:8080/metrics
```

Accepted files: PDF (digital and scanned), PNG/JPG, DOCX, CSV, XLSX, JSON.

## Tests and evaluation

```sh
uv run pytest -q                    # everything
uv run pytest --requirements -q     # and a table of each requirement in docs/requirements.md
uv run python -m evaluation.run --with-llm   # accuracy, PII recall, leaks, speed -> evaluation/REPORT.md
```

Many tests need the models in `models/` and skip or fail without them. Results:

| What | Result | Where |
|---|---|---|
| PII detector choice (160 texts, 6,422 values) | GLiNER + Chitragupta + ID rules missed 6.2% of values (names 98.9% hidden, IDs 97.6%), wrongly hid 4.2% of other words | benchmarks/results/pii_detectors.md (run 15 Dec 2026) |
| OCR engine choice (60 documents) | RapidOCR read 98.4% of values after clean-up, 0.66 s per page | benchmarks/results/ocr_engines.md |
| Field accuracy and PII precision/recall on seeds 101-110 | **Not measured yet** (needs the models and Splash) | evaluation/REPORT.md |

## Assumptions

- Two bill layouts (BESCOM, TANGEDCO). Another board is a file in `config/boards/`.
- English documents; other languages are a file in `config/languages/`.
- A deed is always RESTRICTED: only a local model may see it, and only cleaned.
- A public notice may go out as written only after the detectors find nothing personal in it.

## Known limitations

- Accuracy, PII precision/recall, latency and cost have not been measured end to end yet.
- Image-level redaction of scans (a bonus item) is not built.
- The injection guard is a phrase list. Other guards back it up (see DESIGN.md).
- Classification is by keywords. A document it is unsure of is UNKNOWN, which is never sent to
  an LLM.
- SQLite and local files: fine for one machine. DESIGN.md says what changes for scale.
