# Requirements and how each one is proved

This list is our definition of done. It covers sections 4 to 7 of the brief. Each row whose last column is a number has at least one test in `tests/acceptance/` tagged with its ID (`@req("ID")`). The number is the step of the build the row was finished in. It is a leftover of the plan that was used to build the service, and that plan is no longer in the repository; `tests/plugin.py` still reads it, to know which rows need a test. "Bonus" means no test. Run `uv run pytest --requirements` for the current status.

The tests use the service from outside, as a user would. **LLM spies** are stand-in LLMs, one local and one external, that record everything sent to them.

## Uploading and classifying (4.1, 4.2)

| ID | Requirement | What the test checks | Build step |
|---|---|---|---|
| ING-1 | Accept digital PDF, scanned PDF, PNG, JPG, DOCX, CSV, XLSX, JSON | Upload one of each. All are accepted and finish. HTML and multi-page TIFF (added after the submission tag, from the brief's format list) have their own tests in `tests/test_html_documents.py`, `tests/readers/test_html.py` and `tests/readers/test_tiff.py`, not under this ID. | 17 |
| ING-2 | Return an ID, process in the background | Upload returns 202 and an ID while the status is still `queued`. It later becomes `completed`. | 9 |
| ING-3 | Multi-page documents | A 5-page deed returns fields from its first and last pages | 16 |
| CLS-1 | Find the document type | Every sample gets its true type. Unrelated text gets `UNKNOWN`. | 18 |
| CLS-2 | Find the sensitivity level | Every sample gets its expected level. A bill containing a PAN rises to `RESTRICTED`. | 18 |
| CLS-3 | Never classify by sending raw content out | No LLM spy is called before the type is decided, or at all for `UNKNOWN` | 14 |

## Reading each type (4.3)

| ID | Requirement | What the test checks | Build step |
|---|---|---|---|
| STR-1 | Spreadsheets are read without an LLM | CSV, XLSX and JSON all work and the LLM spies see nothing | 17 |
| STR-2 | Work out columns, hide personal ones | Columns have types. Names, PAN and Aadhaar are hidden, even under an unhelpful heading. | 17 |
| BILL-1 | Read all the listed bill fields | Both boards' digital bills match the correct answers | 9 |
| BILL-2 | New board with little or no code | Adding one YAML file for an invented board is enough to read its bill | 9 |
| BILL-3 | Scanned bills | The noisy scan gets at least 90% of fields right | 15 |
| DEED-1 | Document number, registration date, sub-registrar office | Match the correct answers | 16 |
| DEED-2 | Sellers and buyers: name, relation, age, address, Aadhaar, PAN | All people found and matched. IDs appear masked. | 16 |
| DEED-3 | Property: survey and plot number, area and unit, village, taluk, district | Match the correct answers | 16 |
| DEED-4 | Boundaries on four sides | All four found, with neighbours' names hidden | 16 |
| DEED-5 | Sale amount, checked against words | Matches. A deed whose words and figures differ gets a warning. | 16 |
| DEED-6 | Stamp duty and registration fee | Match the correct answers | 16 |
| DEED-7 | Witness names | All found and hidden | 16 |
| PUB-1 | Notice title, authority, date, reference, summary | First four match. Summary is present and at most 60 words. | 18 |
| PUB-2 | Send raw only after confirming no personal data | A clean notice goes out as written. One naming an officer goes out with the name hidden. | 18 |

## Protecting personal data (4.4)

| ID | Requirement | What the test checks | Build step |
|---|---|---|---|
| PII-1 | At least two detection methods | With any one layer switched off, the others still catch their own examples | 10 |
| PII-2 | Masking, tokens and removal, set per field and level | One document shows all three. Editing `redaction.yaml` changes the result. | 14 |
| PII-3 | Same person, same token | In a deed prompt, a name written two ways has one token, and two people have two | 16 |
| PII-4 | Vault encrypted, per document, with expiry | No value is readable in the data folder. One document's key can't open another's. Entries vanish on time. | 19 |
| PII-5 | Only the service can restore values | Prompts and stored results hold only tokens. A permitted user gets originals back. | 14 |
| PII-6 | Black out scanned images (stretch) | Saved as a flat image with the regions covered | Bonus |

## LLM gateway (4.5)

| ID | Requirement | What the test checks | Build step |
|---|---|---|---|
| **LEAK-1** | **No sensitive value reaches an LLM** | **Every sample type, 3 versions each, with rules switched off so the LLM is asked as much as possible. No prompt contains any personal value.** | 18 |
| GW-1 | One gateway for all LLM calls | No other code can import a network library | 12 |
| GW-2 | Policy by sensitivity level | One document per level. Only the permitted spy is called, with the permitted form of text. | 18 |
| GW-3 | Final scan, blocking when unsure | A value the detectors miss is planted. The call is blocked and the spies see nothing. | 14 |
| GW-4 | Checked replies, with retry and fallback | Broken replies are retried, then rule results are returned | 14 |
| GW-5 | Hidden instructions in documents | The trap deed is flagged and never sent | 16 |
| GW-6 | Log every call without personal data | Each call has document, model, policy, prompt hash, tokens, time and outcome, and no personal value | 14 |
| GW-7 | Any provider | The same document works with the mock and with an OpenAI-style server by changing settings only | 14 |

## Results (4.6)

| ID | Requirement | What the test checks | Build step |
|---|---|---|---|
| OUT-1 | JSON with type, level and fields hidden by default | For every sample, the reply fits the published shape and contains no personal value | 18 |
| OUT-2 | Confidence and source on every field | Present on every field of every sample, with only allowed values | 18 |
| OUT-3 | Warnings for sums that don't add up | Wrong units, wrong total (a difference of up to 1.00 is allowed, as real bills round the total to a whole rupee) and mismatched deed amounts each get their own warning | 16 |
| OUT-4 | Trace of steps and LLM use | Lists each step, whether an LLM was used, and under which policy | 14 |
| OUT-5 | Restore originals for permitted users | Viewer gets 403. Privileged user gets real values. The access is logged. | 9 |

## Tricky documents (section 8)

| ID | Requirement | What the test checks | Build step |
|---|---|---|---|
| EDGE-1 | Rotated scans | A bill turned 90, 180 and 270 degrees, and tilted, is still read | 15 |
| EDGE-2 | Partly unreadable text | A smudged field comes back empty or flagged for review, never confidently wrong | 15 |
| EDGE-3 | Several sellers and buyers | 2 sellers and 3 buyers stay separate, each with their own details | 16 |
| EDGE-4 | Indian number format and words | `₹12,34,567.00` and "Twelve Lakh Thirty-Four Thousand Five Hundred Sixty Seven" give the same amount | 16 |

## Non-functional (section 5), where a test makes sense

| ID | Requirement | What the test checks | Build step |
|---|---|---|---|
| RUN-1 | One command to run | `uv run padpp` starts and `/health` answers | 9 |
| SEC-1 | Secrets from the environment, none in the repo | No secret is found in tracked files. The service won't start with a missing key. | 9 |
| SEC-2 | Originals encrypted | The stored file contains none of the original text | 9 |
| SEC-3 | Files deleted on time | Gone once the set period has passed | 19 |
| DPDP-1 | Erase a person's data on request | One request by PAN removes every linked document, and the data can't be recovered | 19 |
| REL-1 | Repeats are safe | The same file twice is one document. Processing again gives the same result. | 9 |
| REL-2 | Retries with growing waits | A failing LLM and a failing OCR are each tried three times, with longer waits | 15 |
| REL-3 | Works when the LLM is down | Rule results come back with a warning | 14 |
| OBS-1 | Structured logs without personal data | Every log line is valid JSON with only permitted fields | 9 |
| OBS-2 | Basic metrics | Documents, LLM calls, redactions and failures are counted | 19 |
| EXT-1 | Easy to add a type | A pretend property tax receipt works with one folder and two lines | 18 |
| COST-1 | No LLM when rules are enough | A complete bill makes no LLM calls | 14 |

## Proved by a document, not a test

| ID | Requirement | Where | Build step |
|---|---|---|---|
| DOC-1 | Setup, samples, limits | `README.md` | 21 |
| DOC-2 | Architecture, data flow, threat model, trade-offs, 1 million documents a month | `DESIGN.md` | 21 |
| DOC-3 | DPDP and Aadhaar rules | `DESIGN.md` | 21 |
| DOC-4 | Time for a 5-page scan, bottlenecks, cost per document | `evaluation/REPORT.md` | 20 |
| DOC-5 | Accuracy by field, detection precision and recall | `evaluation/REPORT.md` | 20 |
| DOC-6 | Hours, what's done, AI use | `SUBMISSION.md` | 21 |

## Where it stands

`uv run pytest --requirements -q` on the final commit, with the models (16 Dec 2026): **53 of 61 met**.
The other eight are DOC-1 to DOC-6 (proved by a document, checked by review, not by a test), PII-6
(image redaction, a bonus, not started) and GW-4, which the table shows as "NOT CHECKED". GW-4 shows
that only because the strict-`xfail` test of the BESCOM tariff limit (DESIGN.md section 7) carries the
GW-4 tag and is an expected failure, which the report does not count as a pass; GW-4's three checking tests pass. Without the detector models,
tests that need them skip with a reason, and a skipped requirement is never counted as met.
