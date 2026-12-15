# PADPP explained: what to know for the walkthrough

Everything here describes what the code on `duet/finish` does. File names are given so you can
open them. Where something was not measured, it says so.

## 1. The system in one picture

```
            POST /documents (file)                 GET /documents/{id}[?rehydrate=true]
                    |                                          ^
                    v                                          |
   api/ ---- accept: size, type, duplicate check -----> storage/: encrypted original,
                    |                                  SQLite (status, results, audit)
                    v
   worker.py: one job at a time, retries, time limit
                    |
                    v
   pipeline.py ===================== TRUSTED ZONE: raw text lives here only ==================
     1 read      readers/      PDF text, OCR for scans, DOCX, CSV/XLSX/JSON
     2 classify  classify/     keyword weights from config/languages/en.yaml, no LLM
     3 rules     doctypes/     one handler per type pulls the fields with rules
     4 check     doctypes/     e.g. units = current - previous; price in words = figures
     5 clean     privacy/      detectors find personal data, level decided, tokens made,
                               originals sealed in the vault
   ================================================================================================
     6 llm       gateway/      ONLY cleaned text (CleanText) may enter. Policy, injection guard,
                               pre-send scan, then the provider. Answers must appear in the text.
                    |
                    v
           UNTRUSTED ZONE: external LLM (mock by default) or local LLM (Splash/Ollama/vLLM)
```

The line between the zones is enforced in code, not by convention:
- `gateway.ask` refuses anything that is not a `CleanText` made by `privacy/` (gateway/gateway.py).
- A test makes sure no file in `src/padpp/` outside `gateway/` imports a network library (GW-1).
- `doctypes/` may not import privacy, gateway, storage or api, so a handler cannot send anything.

## 2. One sale deed, end to end

Use this to answer walkthrough question 1 ("where does each piece of PII live at each step?").

1. **Upload.** `POST /documents` with the viewer key. `api/uploads.py: accept` checks size and
   type, and works out a keyed fingerprint (HMAC) of the bytes so the same file is not processed
   twice. It makes a **per-document key**, and stores the original **encrypted with that key**
   (AES-256-GCM, privacy/crypto.py). The per-document key is itself sealed by the master key from
   the environment. Reply: `202 {document_id, status}`.
   *PII lives in: the encrypted original only.*
2. **Worker** picks the job (worker.py). Crash: retried up to 3 times with longer waits. A bad
   file (`damaged_file`) fails at once.
3. **Read.** PDFs are read in a separate process with a time and memory limit
   (readers/sandbox.py). Scanned pages go through RapidOCR, with straightening and rotation.
   *PII lives in: memory of the worker.*
4. **Classify.** Keywords with weights; must be high enough and clearly ahead of the next type,
   else `UNKNOWN`, which is RESTRICTED and never goes to an LLM (classify/classifier.py).
5. **Rules.** `doctypes/sale_deed/` finds the sections (parties, recitals, schedule), then
   document number, parties with S/o and age, survey and plot numbers, area, boundaries, price
   in figures and words, stamp duty, fee, witnesses.
6. **Check.** Price in words must equal the figures, else a warning. The document is also read
   for phrases like "ignore previous instructions" (gateway/injection.py): a hit adds
   `possible_injection`, and nothing will be sent.
7. **Clean.** Every detector looks through the whole text (privacy/finder.py):
   - ID shapes with validation: Aadhaar with Verhoeff, PAN, phone, email, IFSC, PIN
     (privacy/detectors/id_shapes.py, values/ids.py).
   - Context rules: a value after "Survey No.", "S/o", "residing at", "Stamp Duty Rs."
     (privacy/detectors/context.py, words in config/languages/en.yaml).
   - Names: GLiNER and Chitragupta (two local NER models) run through Microsoft Presidio.
   - Values the rules read (known values), and a safety net: any long number or code that no
     one explained is hidden anyway (privacy/leftovers.py).

   Then the level is decided: a deed is RESTRICTED at least (privacy/sensitivity.py). Each value
   becomes a token like `<PERSON_1>`, the same token for the same person all through the
   document (privacy/tokens.py). Aadhaar is removed from LLM text and masked in output.
   The originals go to the **vault**, sealed with the document's key (privacy/vault.py).
   *PII lives in: the vault (encrypted). The cleaned text has tokens only.*
8. **LLM, only for gaps.** If the rules missed a required field, the gateway is asked, with the
   cleaned text of the relevant sections only. For RESTRICTED, the policy allows only the
   **local** model (config/policy.yaml). No local model configured: nothing is sent
   (`blocked_policy`), and the rules' results stand.
9. **Result.** JSON with `document_type`, `sensitivity_level`, `extracted_fields` (tokens or
   masks), per-field `confidence` and `source`, `warnings`, `validation_errors`,
   `processing_trace`. A privileged caller adds `?rehydrate=true` to get originals from the vault.
10. **Retention.** Originals expire after 24 hours, vault entries after 30 days (settings,
    storage/retention.py). Erasure destroys the document's key first, so anything left behind is
    unreadable.

## 3. Key design decisions

| # | Decision | Why | Trade-off |
|---|---|---|---|
| 1 | **Rules first, LLM only for gaps.** | Cheaper, deterministic, testable. A complete bill makes no LLM call (COST-1). | Each new layout needs config or rules; an LLM alone would adapt faster but leak more and cost more. |
| 2 | **Hide anything any detector finds** (union of layers), plus a safety net for unexplained long numbers. | A missed ID costs far more than a hidden harmless number. | Some harmless numbers get hidden; the LLM may then not fill a field. |
| 3 | **The gateway fails closed.** Policy, injection guard, pre-send scan; any doubt blocks. | The brief's core requirement. Blocking costs a field, never a leak. | More fields are left for human review. |
| 4 | **Only a genuine CleanText can reach the gateway** (a type that only privacy/ can make). | Makes "send raw text by mistake" a programming error that fails at once, not a silent leak. | Some ceremony in the code (Searched, CleanText, is_genuine). |
| 5 | **Reversible tokens, consistent per document**; mask for Aadhaar and PAN in output. | The LLM can still reason ("<PERSON_1> sells to <PERSON_2>"); people can tell IDs apart by the last digits. | The vault must be protected and expired. |
| 6 | **One key per document, sealed by a master key.** | Erasure = destroy one key (crypto-shredding); one document's key cannot open another. | Key management matters: lose the master key and everything is gone. |
| 7 | **Classification without any LLM** (weighted keywords). | Raw text never leaves before we know how sensitive it is. Explainable. | Brittle for very new document types; those come out UNKNOWN (the safe answer). |
| 8 | **Config-driven layouts and words** (config/boards/, config/languages/, policy.yaml, redaction.yaml). | A new board or a policy change is a YAML edit. | Config can be wrong; tests read the config files too. |

## 4. Why there are so many tests

There are about 1,340 test functions. With parameters (each sample, each seed, each level) pytest
runs about 3,000 cases. They fall into four groups:

- **Unit tests** per module (privacy/, readers/, doctypes/, gateway/, values/): detectors,
  Aadhaar checksum, false positives, each field rule.
- **Acceptance tests** (tests/acceptance/), each tagged with a requirement ID from
  docs/requirements.md. `uv run pytest --requirements` prints which requirements pass.
- **The leak proof** (LEAK-1): spy providers record every prompt; the rules are switched off so
  the LLM is asked for everything; the test fails if any personal value from the sample's truth
  file appears in any prompt. Without the models installed, the names cannot be found, so this
  must run on the Mac.
- **Hardening**: hostile PDFs (huge, nested, slow), odd encodings, crashes, retries.

Honest note: the hardening group goes beyond what the brief asks. It exists because the
assignment says the documents are untrusted input.

## 5. Known gaps (say these before they ask)

- **No measured numbers yet** for accuracy, PII precision/recall, speed or cost; the script is
  evaluation/run.py. (Update this line after the Mac run.)
- The local LLM (Splash) path is built but was not benchmarked (`benchmarks/llm_fill.py` was
  never written).
- Image-level redaction of scans (a bonus) is not built.
- Injection detection is a phrase list, the weakest guard. The others hold anyway: the LLM has no
  tools, the document is marked as data in the prompt, and every answer must be found in the text.
- Classification is keyword-based; a new type needs keywords.
- Two board layouts (BESCOM, TANGEDCO). Others need a config file and maybe a rule.
- Runs with `uv run padpp`, not Docker.
- Two deed bugs were found and fixed on 15 Dec (a boundary line "Plot No." read as a name; the
  price not hidden when the rules missed it).

## 6. Likely questions, with short answers

1. **Your detector misses an unusual ID format. What happens?** The safety net hides any long
   number or code that nothing explained. Then the pre-send scan looks at the finished prompt
   for ID shapes (even with odd spacing or OCR letters for digits) and long numbers, and blocks
   the call. The worst case is a short, oddly shaped ID that also passes the scan; output still
   goes through review flags.
2. **Pseudonymization or a self-hosted model for a new type?** Start from the type's floor level
   in privacy/sensitivity.py. If the LLM needs the values themselves (not just their roles), or
   the type is full of IDs, keep it local (RESTRICTED). If tokens keep the meaning, external on
   pseudonymized text is fine. It is one line in policy.yaml either way.
3. **Right to erasure (DPDP)?** `DELETE /documents/{id}` or `POST /erasure-requests` with an ID
   (e.g. a PAN). IDs are stored only as keyed fingerprints, so we can find every document with
   that PAN without storing the PAN. Each document's key is destroyed first, then its files,
   vault rows and records.
4. **A board changes its layout overnight.** Labels and board names are in config/boards/*.yaml.
   Many changes are a YAML edit. If the rules then miss fields, the LLM fills the gaps on
   cleaned text, so the service keeps answering while the rules are fixed.
5. **Monitoring accuracy without people reading documents?** /metrics counts documents, LLM calls,
   redactions and failures. Watch the share of fields that need review, checks that fail (units
   vs readings, totals vs sums), and how often the LLM is asked per board: a jump means a layout
   changed. Synthetic samples per board run as canaries.
6. **How does the LLM know who is who if names are hidden?** Tokens are consistent:
   `<PERSON_1>` is the same person everywhere in that document, even written two ways (PII-3).
7. **What stops a deed from telling the LLM to dump data?** The phrase guard blocks the call; the
   LLM has no tools and never sees originals; answers must appear in the cleaned text.
8. **Why not spaCy?** It was benchmarked against GLiNER and Chitragupta on Indian names; it lost
   (benchmarks/results/pii_detectors.md).
9. **Aadhaar rules?** Aadhaar is never given to an LLM, shown only masked (XXXX-XXXX-1234), and
   the vault keeps only the last four digits.
10. **Scaling to 1 million documents a month?** About 23 a minute on average, more at peaks. The
    API is light; OCR and the NER models are the cost. Run more workers (the queue is in the
    database), move SQLite to PostgreSQL and files to object storage with KMS keys. Size it from
    the measured seconds per page (not yet measured).

## 7. Where to look in the code

| Topic | File |
|---|---|
| The steps | src/padpp/pipeline.py |
| API and roles | src/padpp/api/app.py, api/auth.py |
| Detectors | src/padpp/privacy/finder.py, privacy/detectors/ |
| Tokens, masking, vault | privacy/tokens.py, privacy/redaction.py, config/redaction.yaml, privacy/vault.py |
| Gateway | gateway/gateway.py, gateway/policy.py, config/policy.yaml, gateway/scan.py |
| Document types | doctypes/eb_bill/, doctypes/sale_deed/, doctypes/structured/, doctypes/public_notice/ |
| Erasure and expiry | storage/retention.py |
| Evaluation | evaluation/run.py |
