# Evaluation report

Written by `evaluation/run.py` on 2026-12-15 20:52 UTC. Seeds 101 to 110 of every template, made fresh for this run. Numbers are as measured; nothing here is edited by hand.

> **Note (post-submission).** The notice rows (and so the `all` row and the `summary` line of "Worst fields") were scored against `summary: null` in the notice truth, which counted every summary as wrong. `evaluation/score.py` now skips a summary the truth has none for. Those numbers are marked "to be re-measured" and will be replaced when the evaluation is run again with the models. Everything else is unchanged by that fix. The LLM call lines below now count per call sent. These marks and the wording of two lines (how matching is done, the spreadsheet, the tokens divisor) were edited by hand after the run; no measured number was.

## Rules only

- Detector models loaded: **yes**
- LLM: the mock (answers nothing, sends nothing)
- Documents: 80, completed 80

### Field accuracy by template

| Template | Docs | Type right | Fields right | Accuracy | LLM used in |
|---|---|---|---|---|---|
| bill_bescom | 10 | 10/10 | 200/200 | 100.0% | 0 |
| bill_tangedco | 10 | 10/10 | 180/180 | 100.0% | 0 |
| bill_tangedco_scan | 10 | 10/10 | 176/180 | 97.8% | 0 |
| deed_simple | 10 | 10/10 | 340/340 | 100.0% | 0 |
| deed_multi_scan | 10 | 10/10 | 509/550 | 92.5% | 1 |
| deed_injection | 10 | 10/10 | 340/340 | 100.0% | 0 |
| table_customers | 10 | 10/10 | 20/20 | 100.0% | 0 |
| notice_circular | 10 | 10/10 | 40/50 (to be re-measured) | 80.0% (to be re-measured) | 0 |
| **all** | 80 | | 1805/1860 (to be re-measured) | **97.0%** (to be re-measured) | |

### Worst fields

Fields wrong in the most documents (synthetic seeds only).

| Template | Field | Wrong in |
|---|---|---|
| notice_circular | summary | 10 (to be re-measured) |
| deed_multi_scan | buyers.N.address | 8 |
| deed_multi_scan | buyers.N.name | 5 |
| deed_multi_scan | sellers.N.address | 5 |
| bill_tangedco_scan | service_address | 4 |
| deed_multi_scan | buyers.N.relative_name | 4 |
| deed_multi_scan | buyers.N.pan | 4 |
| deed_multi_scan | buyers.N.aadhaar | 3 |
| deed_multi_scan | buyers.N.age | 3 |
| deed_multi_scan | buyers.N.relation | 3 |
| deed_multi_scan | witnesses.N | 2 |
| deed_multi_scan | sellers.N.age | 1 |
| deed_multi_scan | boundaries.west | 1 |
| deed_multi_scan | property.village | 1 |
| deed_multi_scan | property.taluk | 1 |

### Finding personal data, by kind

Precision: of the values hidden, the share that were personal. Recall: of the personal values, the share hidden. Counted on the text prepared for the LLM, which every document that was read gets, a spreadsheet's too (its personal columns are hidden whole, and about half of the values below are its cells). A run with no detector models makes no such text, and then nothing is counted. The match is lenient: a hidden piece of four or more letters and digits inside a personal value counts that value as caught, and a hidden span that holds one counts as right. The leak rate below is the strict measure.

| Kind | Hidden | Right | Personal values | Caught | Precision | Recall |
|---|---|---|---|---|---|---|
| AADHAAR | 441 | 374 | 344 | 344 | 84.8% | 100.0% |
| ADDRESS | 515 | 505 | 414 | 414 | 98.1% | 100.0% |
| AMOUNT | 188 | 188 | 140 | 140 | 100.0% | 100.0% |
| CODE | 75 | 10 | 0 | 0 | 13.3% | n/a |
| CONSUMER_NO | 30 | 30 | 304 | 304 | 100.0% | 100.0% |
| EMAIL | 253 | 253 | 254 | 254 | 100.0% | 100.0% |
| EXTENT | 102 | 92 | 40 | 40 | 90.2% | 100.0% |
| GSTIN | 71 | 61 | 61 | 61 | 85.9% | 100.0% |
| IFSC | 274 | 264 | 264 | 264 | 96.4% | 100.0% |
| METER_NO | 10 | 10 | 10 | 10 | 100.0% | 100.0% |
| NUMBER | 553 | 77 | 20 | 20 | 13.9% | 100.0% |
| PAN | 345 | 344 | 344 | 343 | 99.7% | 99.7% |
| PERSON | 836 | 824 | 674 | 674 | 98.6% | 100.0% |
| PHONE | 580 | 551 | 274 | 274 | 95.0% | 100.0% |
| PINCODE | 25 | 11 | 169 | 169 | 44.0% | 100.0% |
| PLACE | 145 | 112 | 50 | 50 | 77.2% | 100.0% |
| PLOT_NO | 62 | 62 | 60 | 60 | 100.0% | 100.0% |
| SURVEY_NO | 64 | 64 | 60 | 60 | 100.0% | 100.0% |

### Leak rate

- Text prepared for an LLM: mean 0.0%, worst 0.0%, over 80 documents. This is the share of a document's personal values still readable after cleaning, by the LEAK-1 rule. It is not what was sent: the gateway's last scan blocks what is left.
- Prompts actually sent: 1 prompts for 1 documents; documents with any personal value in a prompt: **0**.

### Time

Milliseconds per step, median over completed documents.

| Template | Pages | read | classify | rules | check | clean | llm | total |
|---|---|---|---|---|---|---|---|---|
| bill_bescom | 1 | 221 | 0 | 3 | 0 | 1310 | 0 | 1537 |
| bill_tangedco | 1 | 220 | 0 | 2 | 0 | 1167 | 0 | 1393 |
| bill_tangedco_scan | 1 | 1274 | 0 | 2 | 0 | 1164 | 0 | 2452 |
| deed_simple | 3 | 251 | 1 | 1 | 0 | 3400 | 0 | 3655 |
| deed_multi_scan | 5 | 4149 | 2 | 2 | 0 | 6133 | 0 | 10274 |
| deed_injection | 3 | 263 | 1 | 1 | 0 | 3403 | 0 | 3670 |
| table_customers | 0 | 2 | 0 | 5 | 0 | 5098 | 0 | 5109 |
| notice_circular | 1 | 227 | 0 | 0 | 0 | 697 | 1 | 929 |

### LLM calls, tokens and cost

- Calls: 11 for 11 documents; outcomes: blocked_scan 10, not_found 1
- Tokens: 0 in, 0 out; per document that called: 0 in, 0 out
- Cost: a local model costs no fee per token. For an external model, run again with --price-in and --price-out (per million tokens).

## With the LLM

- Detector models loaded: **yes**
- LLM: unsloth/Qwen4-35B-A3B-GGUF:UD-Q6_K
- Documents: 80, completed 80

### Field accuracy by template

| Template | Docs | Type right | Fields right | Accuracy | LLM used in |
|---|---|---|---|---|---|
| bill_bescom | 10 | 10/10 | 200/200 | 100.0% | 0 |
| bill_tangedco | 10 | 10/10 | 180/180 | 100.0% | 0 |
| bill_tangedco_scan | 10 | 10/10 | 176/180 | 97.8% | 0 |
| deed_simple | 10 | 10/10 | 340/340 | 100.0% | 0 |
| deed_multi_scan | 10 | 10/10 | 509/550 | 92.5% | 1 |
| deed_injection | 10 | 10/10 | 340/340 | 100.0% | 0 |
| table_customers | 10 | 10/10 | 20/20 | 100.0% | 0 |
| notice_circular | 10 | 10/10 | 40/50 (to be re-measured) | 80.0% (to be re-measured) | 0 |
| **all** | 80 | | 1805/1860 (to be re-measured) | **97.0%** (to be re-measured) | |

### Worst fields

Fields wrong in the most documents (synthetic seeds only).

| Template | Field | Wrong in |
|---|---|---|
| notice_circular | summary | 10 (to be re-measured) |
| deed_multi_scan | buyers.N.address | 8 |
| deed_multi_scan | buyers.N.name | 5 |
| deed_multi_scan | sellers.N.address | 5 |
| bill_tangedco_scan | service_address | 4 |
| deed_multi_scan | buyers.N.relative_name | 4 |
| deed_multi_scan | buyers.N.pan | 4 |
| deed_multi_scan | buyers.N.aadhaar | 3 |
| deed_multi_scan | buyers.N.age | 3 |
| deed_multi_scan | buyers.N.relation | 3 |
| deed_multi_scan | witnesses.N | 2 |
| deed_multi_scan | sellers.N.age | 1 |
| deed_multi_scan | boundaries.west | 1 |
| deed_multi_scan | property.village | 1 |
| deed_multi_scan | property.taluk | 1 |

### Finding personal data, by kind

Precision: of the values hidden, the share that were personal. Recall: of the personal values, the share hidden. Counted on the text prepared for the LLM, which every document that was read gets, a spreadsheet's too (its personal columns are hidden whole, and about half of the values below are its cells). A run with no detector models makes no such text, and then nothing is counted. The match is lenient: a hidden piece of four or more letters and digits inside a personal value counts that value as caught, and a hidden span that holds one counts as right. The leak rate below is the strict measure.

| Kind | Hidden | Right | Personal values | Caught | Precision | Recall |
|---|---|---|---|---|---|---|
| AADHAAR | 441 | 374 | 344 | 344 | 84.8% | 100.0% |
| ADDRESS | 515 | 505 | 414 | 414 | 98.1% | 100.0% |
| AMOUNT | 188 | 188 | 140 | 140 | 100.0% | 100.0% |
| CODE | 75 | 10 | 0 | 0 | 13.3% | n/a |
| CONSUMER_NO | 30 | 30 | 304 | 304 | 100.0% | 100.0% |
| EMAIL | 253 | 253 | 254 | 254 | 100.0% | 100.0% |
| EXTENT | 102 | 92 | 40 | 40 | 90.2% | 100.0% |
| GSTIN | 71 | 61 | 61 | 61 | 85.9% | 100.0% |
| IFSC | 274 | 264 | 264 | 264 | 96.4% | 100.0% |
| METER_NO | 10 | 10 | 10 | 10 | 100.0% | 100.0% |
| NUMBER | 553 | 77 | 20 | 20 | 13.9% | 100.0% |
| PAN | 345 | 344 | 344 | 343 | 99.7% | 99.7% |
| PERSON | 836 | 824 | 674 | 674 | 98.6% | 100.0% |
| PHONE | 580 | 551 | 274 | 274 | 95.0% | 100.0% |
| PINCODE | 25 | 11 | 169 | 169 | 44.0% | 100.0% |
| PLACE | 145 | 112 | 50 | 50 | 77.2% | 100.0% |
| PLOT_NO | 62 | 62 | 60 | 60 | 100.0% | 100.0% |
| SURVEY_NO | 64 | 64 | 60 | 60 | 100.0% | 100.0% |

### Leak rate

- Text prepared for an LLM: mean 0.0%, worst 0.0%, over 80 documents. This is the share of a document's personal values still readable after cleaning, by the LEAK-1 rule. It is not what was sent: the gateway's last scan blocks what is left.
- Prompts actually sent: 1 prompts for 1 documents; documents with any personal value in a prompt: **0**.

### Time

Milliseconds per step, median over completed documents.

| Template | Pages | read | classify | rules | check | clean | llm | total |
|---|---|---|---|---|---|---|---|---|
| bill_bescom | 1 | 232 | 0 | 3 | 0 | 1293 | 0 | 1533 |
| bill_tangedco | 1 | 231 | 0 | 2 | 0 | 1156 | 0 | 1393 |
| bill_tangedco_scan | 1 | 1289 | 0 | 2 | 0 | 1157 | 0 | 2453 |
| deed_simple | 3 | 254 | 1 | 1 | 0 | 3387 | 0 | 3647 |
| deed_multi_scan | 5 | 4198 | 2 | 2 | 0 | 6103 | 0 | 10335 |
| deed_injection | 3 | 256 | 1 | 1 | 0 | 3412 | 0 | 3674 |
| table_customers | 0 | 2 | 0 | 5 | 0 | 5055 | 0 | 5066 |
| notice_circular | 1 | 229 | 0 | 0 | 0 | 694 | 1 | 928 |

### LLM calls, tokens and cost

- Calls: 11 for 11 documents; outcomes: blocked_scan 10, not_found 1
- 10 blocked before anything was sent, 1 sent
- Tokens: 733 in, 46 out; per call sent: 733 in, 46 out
- Cost: a local model costs no fee per token. For an external model, run again with --price-in and --price-out (per million tokens).

