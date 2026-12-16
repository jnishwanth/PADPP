# PADPP: a privacy-aware document parser

A service that reads Indian electricity bills, sale deeds, spreadsheets and public notices,
returns structured JSON, and **hides personal data before any of it reaches an LLM**. The
originals are kept encrypted and can be restored only by a privileged caller.

- Design: [DESIGN.md](DESIGN.md)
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
  `models/`, once: about 4.1 GB, so allow some time and disk;
- listens on http://127.0.0.1:8080.

**Memory:** with the models loaded the service needs about 6 to 7 GB of RAM. On an 8 GB machine
close other programs first, and do not run the whole test suite and the service together.

Without the models (no network), the service still runs, but marks every document
`pii_detection_unavailable` and **sends nothing to any LLM**.

There is no Docker file; the brief allows "a single documented command".

**Platforms:**
- **Tested** only on macOS (Apple Silicon).
- **Linux** should work the same way, but has not been tried. Everything installs as Python packages through uv, with no system programs such as Tesseract or poppler. On Linux, `pyproject.toml` takes the CPU-only build of torch.
- **Windows** is not supported: the worker's time limit uses a Unix signal. WSL2 should work as Linux does.
- **No LLM is needed:** Splash or any other model is optional. Without one, the mock is used.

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

The first start made `.env` with five random values: two secrets for encryption and three
keys, sent as `X-API-Key`: viewer (upload, read), privileged (also restore originals), admin
(erase). The commands below use `$VIEWER`, `$PRIVILEGED` and `$ADMIN`; set them from `.env` first:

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

Real reply from a run on 16 Dec 2026 **with the detector models**, on a fresh clone, for the
synthetic `samples/bill_bescom.pdf`. Personal values are tokens, as the API returns them by
default. Cut to a few fields (`…`); the real reply has 20 fields:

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
    "service_address": {"value": "<ADDRESS_1>", "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "units_consumed": {"value": 104, "confidence": 0.95, "source": "deterministic", "needs_review": false},
    "tariff_category": {"value": "LT-1", "confidence": 0.95, "source": "deterministic", "needs_review": false},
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

Without the detector models the same request gives the warning
`{"code": "pii_detection_unavailable", "fields": []}` and `"pii_detection": "unavailable"` in the
`clean` step.

The rules found all 20 fields, so no LLM was asked.

```sh
# Originals back: privileged key only. A viewer key gets 403.
curl -H "X-API-Key: $PRIVILEGED" "localhost:8080/documents/hpk7bYdZrYCf8tZO5mz1_g?rehydrate=true"
# 200; "consumer_name": {"value": "NAVPREET KAUR KHANGURA", ...}   (a synthetic name)

# Erase one document, or every document holding an ID (DPDP right to erasure).
curl -X DELETE -H "X-API-Key: $ADMIN" localhost:8080/documents/hpk7bYdZrYCf8tZO5mz1_g
# {"erased":1}   (a later GET of it is 404 {"error":"not_found"}; a viewer key gets 403)
curl -X POST -H "X-API-Key: $ADMIN" -H "Content-Type: application/json" \
     -d '{"kind":"PAN","value":"ABCDE1234F"}' localhost:8080/erasure-requests
# {"erased":0}   (the number of documents erased)

# Counts for monitoring (no key, no personal data; plain text, Prometheus format).
curl localhost:8080/metrics
curl localhost:8080/health      # {"status":"ok"}
```

Accepted files: PDF (digital and scanned), PNG/JPG, TIFF (every frame is a page, up to 30),
DOCX, HTML (read as text; nothing is fetched or run), CSV, XLSX and JSON. The kind is decided
from the file's bytes, not its name. Anything else is refused with `415 unsupported_type`.

What other documents become (all safe, none of them sent to an LLM unless cleaned first):

- **Utility invoices other than electricity** (water, gas), **rental agreements**, and any
  document whose words the keyword scores do not recognise: `UNKNOWN`, level `RESTRICTED`, no
  fields. Nothing is guessed.
- **Gift deeds** are read as `SALE_DEED` (same parties, property and boundaries; the price
  field is flagged missing when the deed has none).
- **An encumbrance certificate** is `UNKNOWN`, not a deed with wrong header values.
- **Regional-language text only** (Tamil, Hindi): `UNKNOWN`, `RESTRICTED`, nothing read. OCR and
  the keyword lists are English only; a bilingual bill with English labels works.
- **A spreadsheet:** only the first sheet is read (the reply warns `other_sheets_ignored`); a
  JSON file must be a list of records or one record; a text file is a one-column table only if
  it has a one-word heading and short rows under it, so prose is not a table.

## Tests and evaluation

```sh
uv run pytest -q                    # everything
uv run pytest --requirements -q     # and a table of each requirement in docs/requirements.md
uv run python -m evaluation.run --with-llm   # accuracy, PII recall, leaks, speed -> evaluation/REPORT.md
```

Many tests need the models in `models/`. Run `uv run padpp` once first to fetch them (stop it
before running the tests: with the models loaded twice, a small machine runs out of memory). Tests
that load a detector or OCR model directly are **skipped** with a reason when the model is
missing. So are the acceptance and integration tests that send a document through the whole
service: they **skip** (not fail) until the detector models are downloaded, and the skip reason
says to run `uv run padpp` once (about 4.1 GB). A skipped requirement is never counted as met.
The full suite with the models needs about 6 to 7 GB of RAM. `PADPP_MODELS_FOLDER` points the
tests at another models folder. Results, all measured on Nish's Mac (48 GB) on 16 Dec 2026, on
the final commit (`main`, after the tag `submission`):

| What | Result | Where |
|---|---|---|
| Test suite, with the models | **3,472 passed**, 0 failed, 1 skipped, 1 expected failure (`xfail`: the BESCOM tariff limit, DESIGN.md section 7) | `uv run pytest -q` |
| Test suite, without the detector models (OCR models only) | **3,170 passed**, 0 failed, 304 skipped (3 min 15 s). Every test that needs a detector model skips, with its reason | `PADPP_MODELS_FOLDER=<folder with only the OCR files> uv run pytest -q` |
| Requirements met by tests | **53 of 61** with the models. The other 8: DOC-1 to DOC-6 (documents, checked by review, not by a test), PII-6 (image redaction, a bonus, not built) and GW-4, which the table shows as "NOT CHECKED" only because the strict-`xfail` tariff test carries the GW-4 tag; GW-4's own three tests pass | `uv run pytest --requirements -q`, docs/requirements.md |
| Field accuracy, seeds 101-110 (80 synthetic documents) and the held-out bill | **97.3%** with rules only (1,817 of 1,867 fields), **97.4%** with Qwen on Splash (1,819 of 1,867). The 80 synthetic documents alone: 97.6% (1,805 of 1,850), identical in both runs. Type right in 81 of 81 | evaluation/REPORT.md |
| The held-out bill (a layout the rules never saw, made by an independent agent, `samples/heldout/`) | **12 of 17** fields with rules only, **14 of 17** with the LLM | evaluation/REPORT.md |
| Notice summaries | 10 of 10 notices summarised by the LLM, each sent as public raw text after the detectors found nothing personal | evaluation/REPORT.md |
| Finding personal data, same 81 documents | Recall **99.97%** (3,487 of 3,488 values; one PAN missed). Precision 95.7% for PERSON, ADDRESS, AADHAAR, PAN, PHONE and EMAIL together (2,853 of 2,980 hidden values, the sum of those rows of the table in REPORT.md), 85.6% over every kind (3,837 of 4,484; the catch-all NUMBER and CODE kinds over-hide). Matching is lenient: a hidden piece of four or more characters inside a value counts it as caught. About half of the values are spreadsheet cells | evaluation/REPORT.md |
| Personal values in prompts sent | **0** documents, of **12** documents whose prompt was sent (0 blocked). The real proof is the spy test in tests/integration/test_no_pii_reaches_llm.py | evaluation/REPORT.md |
| LLM size | 511 tokens in and 289 out per call sent (12 calls in 81 documents) | evaluation/REPORT.md |
| Time per document (median, rules only) | 1.4 s (notice) to 1.5 s (digital bill), 1.7 s (held-out bill), 2.4 s (scanned bill), 3.7 s (3-page deed), 5.2 s (spreadsheet), 10.3 s (5-page scanned deed) | evaluation/REPORT.md |
| PII detector choice (160 texts, 6,422 values) | GLiNER + Chitragupta + ID rules missed 6.2% of values (names 98.9% hidden, IDs 97.6%, **addresses only 63.8%**), wrongly hid 4.2% of other words | benchmarks/results/pii_detectors.md (run 15 Dec 2026) |
| OCR engine choice (60 documents) | RapidOCR read 98.4% of values after clean-up, 0.66 s per page | benchmarks/results/ocr_engines.md |

**Read the accuracy with care.** The 80 synthetic documents come from the same generator the
rules were written for (new seeds, same templates). 97% says the rules read these layouts; it
does not say how they do on a real bill from another printer. The one bill from another maker
(the held-out bill) is one document: rules got 12 of its 17 fields, and the LLM two more. It is
a first look, not a measure. The benchmark's address figure (63.8%, on harder, varied texts) is
the more honest guide to addresses than the evaluation's 100%.

**The LLM helps a little.** The evaluation was run twice, rules only and with Qwen4-35B-A3B
(Q6_K) on Splash. The synthetic documents score the same, because the rules fill almost every
field. The LLM fills the notices' summaries (10 of 10, each sent as the public text it is) and
two more fields of the held-out bill (12 to 14 of 17), and found nothing for one deed.

## After the submission tag

The tag `submission` (commit `0a72302`) is what was handed in. These changes came after it. The
exact list is `git log submission..main --oneline`.

- **IDs:** an ID written with any dash, a soft hyphen or an invisible break between its parts
  (en dash, Unicode hyphen, minus, zero-width space) is now caught by the detector, the safety
  net and the last scan. Before, it passed all three.
- **Look-alikes:** hidden instructions are seen through look-alike letters (Cyrillic or Greek),
  an invisible join between words, and more wordings.
- **Short addresses:** the street of a three-part address, or of a two-part one with a door
  number, is looked for again in the last scan.
- **One person, one token:** the same person written with and without a title ("Thiru.") gets
  one token (PII-3).
- **Notices:** a notice's title and issuing authority hide a person's name when the detectors
  find one; its reference number is shown, not hidden by a detector's guess. A law cited by
  number and year, even split by a line break, is no longer hidden or blocked, so the 10 notice
  summaries are sent as public text and are no longer lost to the last scan.
- **Free text:** when the detectors did not run, a deed's boundary text is shown as null, as a
  table's text already was.
- **Classification:** an encumbrance certificate is no longer read as a sale deed.
- **Formats:** HTML and multi-page TIFF are read. A top-level JSON object is read as one row.
  A workbook with more than one sheet warns `other_sheets_ignored`. Prose with no comma is not
  a CSV.
- **Spreadsheets:** dates and amounts in a typed column are no longer hidden as unexplained
  numbers; a long number or an ID in the column still is.
- **Evaluation:** the notice-summary scoring artifact is fixed (10 of 10 were wrongly marked
  wrong); amounts in the held-out truth are read as Decimals (it scored 8 of 17 for what is
  12 of 17); tokens are per call sent; the held-out bill is added; REPORT.md was run again.
- **Tests:** the storage leak check reads text runs, so a chance match inside encrypted bytes no
  longer fails it; tests that need the detector models skip with a reason without them.

Of the 9 tests that failed on the submission commit, none fails now. Four had come from known,
fail-safe limits (DESIGN.md section 7), now asked about a field the final scan does not block;
the BESCOM tariff has its own strict `xfail` test. One was a real fault (PII-3, above). Three
were bugs in the tests themselves, and the flaky storage check is fixed.

## Assumptions

- Two bill layouts (BESCOM, TANGEDCO). Another board is a file in `config/boards/`.
- English documents; other languages are a file in `config/languages/`. A document in a regional
  language alone is `UNKNOWN` and `RESTRICTED`: nothing is read, nothing is sent.
- A deed is always RESTRICTED: only a local model may see it, and only cleaned.
- A public notice may go out as written only after the detectors find nothing personal in it.

## Known limitations

- Accuracy is measured on synthetic documents from the generator the rules were written for,
  and on one held-out bill. Addresses are the weakest kind on varied text (63.8% in the detector
  benchmark). A scanned deed's buyer addresses are wrong in 8 of 10 documents.
- The local LLM path ran, but on 12 documents only, 10 of them notice summaries; its effect on
  accuracy elsewhere is small and not well measured.
- A personal column of a spreadsheet follows `config/redaction.yaml` for its kind (a token, a
  mask or nothing), and `?rehydrate=true` brings the cells back from the vault (an Aadhaar only as
  its last four digits). A spreadsheet's other cells keep their words only when the detectors ran;
  without them text cells are blanked.
- A spreadsheet reads its first sheet only; a JSON file must be a list of records or one record.
- Rental agreements, utility invoices other than electricity, and regional-language-only text
  are `UNKNOWN` and read no fields. A scanned page is read with English OCR only. The injection
  phrase list is English only.
- A PAN spelled with a space between every character, an email written with [at] and [dot], and
  an ID written in words pass every layer and the last scan (DESIGN.md section 3).
- Notices written in other wordings can lose their reference number or issuing authority (for
  example "G.O.(Ms) No." or a commission as the authority). Two boundary sides printed on one
  line are read as one.
- The BESCOM tariff limit and other fail-safe limits are in DESIGN.md section 7.
- Image-level redaction of scans (a bonus item) is not built.
- The injection guard is a phrase list. Other guards back it up (see DESIGN.md).
- Classification is by keywords. A document it is unsure of is UNKNOWN, which is never sent to
  an LLM.
- There is no native Anthropic provider; any OpenAI-compatible server works.
- SQLite and local files: fine for one machine. DESIGN.md says what changes for scale.
