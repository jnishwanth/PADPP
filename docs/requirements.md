# Requirements and how each one is proved

This list is my definition of done. It covers sections 4 to 7 of the brief ([brief.md](brief.md)). Each row has at least one test in `tests/acceptance/` tagged with its ID (`@req("ID")`), except the DOC rows, which a document proves, and the bonus marked "(stretch)". A requirement is met only when every one of its tests passes; a test marked `xfail` makes it a known limit. Run `uv run pytest --requirements` for the current status.

The tests use the service from outside, as a user would. **LLM spies** are stand-in LLMs, one local and one external, that record everything sent to them.

## Uploading and classifying (4.1, 4.2)

| ID | Requirement | What the test checks |
|---|---|---|
| ING-1 | Accept digital PDF, scanned PDF, PNG, JPG, DOCX, CSV, XLSX, JSON | Upload one of each. All are accepted and finish. HTML and multi-page TIFF (added after the submission tag, from the brief's format list) have their own tests in `tests/test_html_documents.py`, `tests/readers/test_html.py` and `tests/readers/test_tiff.py`, not under this ID. |
| ING-2 | Return an ID, process in the background | Upload returns 202 and an ID while the status is still `queued`. It later becomes `completed`. |
| ING-3 | Multi-page documents | A 5-page deed returns fields from its first and last pages |
| CLS-1 | Find the document type | Every sample gets its true type. Unrelated text gets `UNKNOWN`. |
| CLS-2 | Find the sensitivity level | Every sample gets its expected level. A bill containing a PAN rises to `RESTRICTED`. |
| CLS-3 | Never classify by sending raw content out | No LLM spy is called before the type is decided, or at all for `UNKNOWN` when no local model is set up. With one, only the local model is asked, with cleaned text (`tests/integration/test_type_suggestion.py`, `tests/integration/test_generic_type.py`) |

## Reading each type (4.3)

| ID | Requirement | What the test checks |
|---|---|---|
| STR-1 | Spreadsheets are read without an LLM | CSV, XLSX and JSON all work and the LLM spies see nothing |
| STR-2 | Work out columns, hide personal ones | Columns have types. Names, PAN and Aadhaar are hidden, even under an unhelpful heading. |
| BILL-1 | Read all the listed bill fields | Both boards' digital bills match the correct answers |
| BILL-2 | New board with little or no code | Adding one YAML file for an invented board is enough to read its bill |
| BILL-3 | Scanned bills | The noisy scan gets at least 90% of fields right |
| DEED-1 | Document number, registration date, sub-registrar office | Match the correct answers |
| DEED-2 | Sellers and buyers: name, relation, age, address, Aadhaar, PAN | All people found and matched. IDs appear masked. |
| DEED-3 | Property: survey and plot number, area and unit, village, taluk, district | Match the correct answers |
| DEED-4 | Boundaries on four sides | All four found, with neighbours' names hidden |
| DEED-5 | Sale amount, checked against words | Matches. A deed whose words and figures differ gets a warning. |
| DEED-6 | Stamp duty and registration fee | Match the correct answers |
| DEED-7 | Witness names | All found and hidden |
| PUB-1 | Notice title, authority, date, reference, summary | First four match. Summary is present and at most 60 words. |
| PUB-2 | Send raw only after confirming no personal data | A clean notice goes out as written. One naming an officer goes out with the name hidden. |

## Protecting personal data (4.4)

| ID | Requirement | What the test checks |
|---|---|---|
| PII-1 | At least two detection methods | With any one layer switched off, the others still catch their own examples |
| PII-2 | Masking, tokens and removal, set per field and level | One document shows all three. Editing `redaction.yaml` changes the result. |
| PII-3 | Same person, same token | In a deed prompt, a name written two ways has one token, and two people have two |
| PII-4 | Vault encrypted, per document, with expiry | No value is readable in the data folder. One document's key can't open another's. Entries vanish on time. |
| PII-5 | Only the service can restore values | Prompts and stored results hold only tokens. A permitted user gets originals back. |
| PII-6 | Black out scanned images (stretch) | Saved as a flat image with the regions covered |

## LLM gateway (4.5)

| ID | Requirement | What the test checks |
|---|---|---|
| **LEAK-1** | **No sensitive value reaches an LLM** | **Every sample type, 3 versions each, with rules switched off so the LLM is asked as much as possible. No prompt contains any personal value.** |
| GW-1 | One gateway for all LLM calls | No other code can import a network library |
| GW-2 | Policy by sensitivity level | One document per level. Only the permitted spy is called, with the permitted form of text. |
| GW-3 | Final scan, blocking when unsure | A value the detectors miss is planted. The call is blocked and the spies see nothing. |
| GW-4 | Checked replies, with retry and fallback | Broken replies are retried, then rule results are returned |
| GW-5 | Hidden instructions in documents | The trap deed is flagged and never sent |
| GW-6 | Log every call without personal data | Each call has document, model, policy, prompt hash, tokens, time and outcome, and no personal value |
| GW-7 | Any provider | The same document works with the mock and with an OpenAI-style server by changing settings only |

## Results (4.6)

| ID | Requirement | What the test checks |
|---|---|---|
| OUT-1 | JSON with type, level and fields hidden by default | For every sample, the reply fits the published shape and contains no personal value |
| OUT-2 | Confidence and source on every field | Present on every field of every sample, with only allowed values |
| OUT-3 | Warnings for sums that don't add up | Wrong units, wrong total (a difference of up to 1.00 is allowed, as real bills round the total to a whole rupee) and mismatched deed amounts each get their own warning |
| OUT-4 | Trace of steps and LLM use | Lists each step, whether an LLM was used, and under which policy |
| OUT-5 | Restore originals for permitted users | Viewer gets 403. Privileged user gets real values. The access is logged. |

## Tricky documents (section 8)

| ID | Requirement | What the test checks |
|---|---|---|
| EDGE-1 | Rotated scans | A bill turned 90, 180 and 270 degrees, and tilted, is still read |
| EDGE-2 | Partly unreadable text | A smudged field comes back empty or flagged for review, never confidently wrong |
| EDGE-3 | Several sellers and buyers | 2 sellers and 3 buyers stay separate, each with their own details |
| EDGE-4 | Indian number format and words | `₹12,34,567.00` and "Twelve Lakh Thirty-Four Thousand Five Hundred Sixty Seven" give the same amount |

## Non-functional (section 5), where a test makes sense

| ID | Requirement | What the test checks |
|---|---|---|
| RUN-1 | One command to run | `uv run padpp` starts and `/health` answers |
| SEC-1 | Secrets from the environment, none in the repo | No secret is found in tracked files. The service won't start with a missing key. |
| SEC-2 | Originals encrypted | The stored file contains none of the original text |
| SEC-3 | Files deleted on time | Gone once the set period has passed |
| DPDP-1 | Erase a person's data on request | One request by PAN removes every linked document, and the data can't be recovered |
| REL-1 | Repeats are safe | The same file twice is one document. Processing again gives the same result. |
| REL-2 | Retries with growing waits | A failing LLM and a failing OCR are each tried three times, with longer waits |
| REL-3 | Works when the LLM is down | Rule results come back with a warning |
| OBS-1 | Structured logs without personal data | Every log line is valid JSON with only permitted fields |
| OBS-2 | Basic metrics | Documents, LLM calls, redactions and failures are counted |
| EXT-1 | Easy to add a type | A pretend property tax receipt works with one folder and two lines |
| COST-1 | No LLM when rules are enough | A complete bill makes no LLM calls |

## Proved by a document, not a test

| ID | Requirement | Where |
|---|---|---|
| DOC-1 | Setup, samples, limits | `README.md` |
| DOC-2 | Architecture, data flow, threat model, trade-offs, 1 million documents a month | `DESIGN.md` |
| DOC-3 | DPDP and Aadhaar rules | `DESIGN.md` |
| DOC-4 | Time for a 5-page scan, bottlenecks, cost per document | `evaluation/REPORT.md` |
| DOC-5 | Accuracy by field, detection precision and recall | `evaluation/REPORT.md` |
| DOC-6 | Hours, what's done, AI use | `docs/history.md` (the hand-in's `SUBMISSION.md`) |

## Where it stands

`uv run pytest --requirements -q` on the final commit, with the models (16 Dec 2026): **53 of 61 met**.
The other eight are DOC-1 to DOC-6 (proved by a document, checked by review, not by a test), PII-6
(image redaction, a bonus, not built) and GW-4, shown as "KNOWN LIMIT": its three checking tests
pass, and its fourth is the strict-`xfail` test of the BESCOM tariff limit (DESIGN.md section 7).
Without the detector models, tests that need them skip with a reason, and a skipped requirement is never counted as met.
