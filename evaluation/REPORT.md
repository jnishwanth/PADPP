# Evaluation report

Written by `evaluation/run.py` on 2026-12-16 01:53 UTC. Seeds 101 to 110 of every template, made fresh for this run. Numbers are as measured; nothing here is edited by hand.

## Rules only

- Detector models loaded: **yes**
- LLM: the mock (answers nothing, sends nothing)
- Documents: 81, completed 81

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
| notice_circular | 10 | 10/10 | 40/40 | 100.0% | 10 |
| heldout_bill | 1 | 1/1 | 12/17 | 70.6% | 1 |
| **all** | 81 | | 1817/1867 | **97.3%** | |

### Worst fields

Fields wrong in the most documents (synthetic seeds only).

| Template | Field | Wrong in |
|---|---|---|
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
| AADHAAR | 443 | 374 | 344 | 344 | 84.4% | 100.0% |
| ADDRESS | 516 | 506 | 415 | 415 | 98.1% | 100.0% |
| AMOUNT | 188 | 188 | 140 | 140 | 100.0% | 100.0% |
| CODE | 77 | 11 | 0 | 0 | 14.3% | n/a |
| CONSUMER_NO | 31 | 31 | 305 | 305 | 100.0% | 100.0% |
| EMAIL | 254 | 253 | 254 | 254 | 99.6% | 100.0% |
| EXTENT | 102 | 92 | 40 | 40 | 90.2% | 100.0% |
| GSTIN | 71 | 61 | 61 | 61 | 85.9% | 100.0% |
| IFSC | 274 | 264 | 264 | 264 | 96.4% | 100.0% |
| METER_NO | 11 | 11 | 11 | 11 | 100.0% | 100.0% |
| NUMBER | 454 | 77 | 20 | 20 | 17.0% | 100.0% |
| PAN | 345 | 344 | 344 | 343 | 99.7% | 99.7% |
| PERSON | 839 | 825 | 675 | 675 | 98.3% | 100.0% |
| PHONE | 583 | 551 | 274 | 274 | 94.5% | 100.0% |
| PINCODE | 25 | 11 | 170 | 170 | 44.0% | 100.0% |
| PLACE | 145 | 112 | 51 | 51 | 77.2% | 100.0% |
| PLOT_NO | 62 | 62 | 60 | 60 | 100.0% | 100.0% |
| SURVEY_NO | 64 | 64 | 60 | 60 | 100.0% | 100.0% |

### Leak rate

- Text prepared for an LLM: mean 0.0%, worst 0.0%, over 81 documents. This is the share of a document's personal values still readable after cleaning, by the LEAK-1 rule. It is not what was sent: the gateway's last scan blocks what is left.
- Prompts actually sent: 12 prompts for 12 documents; documents with any personal value in a prompt: **0**.

### Time

Milliseconds per step, median over completed documents.

| Template | Pages | read | classify | rules | check | clean | llm | total |
|---|---|---|---|---|---|---|---|---|
| bill_bescom | 1 | 221 | 0 | 3 | 1 | 1302 | 0 | 1532 |
| bill_tangedco | 1 | 219 | 0 | 2 | 1 | 1166 | 0 | 1395 |
| bill_tangedco_scan | 1 | 1257 | 0 | 2 | 1 | 1164 | 0 | 2430 |
| deed_simple | 3 | 251 | 1 | 1 | 1 | 3422 | 0 | 3679 |
| deed_multi_scan | 5 | 4132 | 2 | 2 | 3 | 6132 | 0 | 10289 |
| deed_injection | 3 | 256 | 1 | 1 | 1 | 3437 | 0 | 3697 |
| table_customers | 0 | 2 | 0 | 5 | 2 | 5154 | 0 | 5167 |
| notice_circular | 1 | 222 | 0 | 0 | 0 | 1176 | 1 | 1405 |
| heldout_bill | 1 | 226 | 0 | 5 | 1 | 1486 | 3 | 1726 |

### LLM calls, tokens and cost

- Calls: 12 for 12 documents; outcomes: not_found 12
- 0 blocked before anything was sent, 12 sent
- Tokens: 0 in, 0 out; per call sent: 0 in, 0 out
- Cost: a local model costs no fee per token. For an external model, run again with --price-in and --price-out (per million tokens).

## With the LLM

- Detector models loaded: **yes**
- LLM: unsloth/Qwen4-35B-A3B-GGUF:UD-Q6_K
- Documents: 81, completed 81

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
| notice_circular | 10 | 10/10 | 40/40 | 100.0% | 10 |
| heldout_bill | 1 | 1/1 | 14/17 | 82.4% | 1 |
| **all** | 81 | | 1819/1867 | **97.4%** | |

### Worst fields

Fields wrong in the most documents (synthetic seeds only).

| Template | Field | Wrong in |
|---|---|---|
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
| AADHAAR | 443 | 374 | 344 | 344 | 84.4% | 100.0% |
| ADDRESS | 516 | 506 | 415 | 415 | 98.1% | 100.0% |
| AMOUNT | 188 | 188 | 140 | 140 | 100.0% | 100.0% |
| CODE | 77 | 11 | 0 | 0 | 14.3% | n/a |
| CONSUMER_NO | 31 | 31 | 305 | 305 | 100.0% | 100.0% |
| EMAIL | 254 | 253 | 254 | 254 | 99.6% | 100.0% |
| EXTENT | 102 | 92 | 40 | 40 | 90.2% | 100.0% |
| GSTIN | 71 | 61 | 61 | 61 | 85.9% | 100.0% |
| IFSC | 274 | 264 | 264 | 264 | 96.4% | 100.0% |
| METER_NO | 11 | 11 | 11 | 11 | 100.0% | 100.0% |
| NUMBER | 454 | 77 | 20 | 20 | 17.0% | 100.0% |
| PAN | 345 | 344 | 344 | 343 | 99.7% | 99.7% |
| PERSON | 839 | 825 | 675 | 675 | 98.3% | 100.0% |
| PHONE | 583 | 551 | 274 | 274 | 94.5% | 100.0% |
| PINCODE | 25 | 11 | 170 | 170 | 44.0% | 100.0% |
| PLACE | 145 | 112 | 51 | 51 | 77.2% | 100.0% |
| PLOT_NO | 62 | 62 | 60 | 60 | 100.0% | 100.0% |
| SURVEY_NO | 64 | 64 | 60 | 60 | 100.0% | 100.0% |

### Leak rate

- Text prepared for an LLM: mean 0.0%, worst 0.0%, over 81 documents. This is the share of a document's personal values still readable after cleaning, by the LEAK-1 rule. It is not what was sent: the gateway's last scan blocks what is left.
- Prompts actually sent: 12 prompts for 12 documents; documents with any personal value in a prompt: **0**.

### Time

Milliseconds per step, median over completed documents.

| Template | Pages | read | classify | rules | check | clean | llm | total |
|---|---|---|---|---|---|---|---|---|
| bill_bescom | 1 | 227 | 0 | 3 | 1 | 1290 | 0 | 1526 |
| bill_tangedco | 1 | 227 | 0 | 2 | 1 | 1157 | 0 | 1390 |
| bill_tangedco_scan | 1 | 1266 | 0 | 2 | 1 | 1164 | 0 | 2443 |
| deed_simple | 3 | 255 | 1 | 1 | 1 | 3418 | 0 | 3677 |
| deed_multi_scan | 5 | 4138 | 2 | 2 | 3 | 6108 | 0 | 10257 |
| deed_injection | 3 | 258 | 1 | 1 | 1 | 3457 | 0 | 3727 |
| table_customers | 0 | 2 | 0 | 5 | 2 | 5160 | 0 | 5173 |
| notice_circular | 1 | 231 | 0 | 0 | 0 | 1196 | 2825 | 4261 |
| heldout_bill | 1 | 239 | 0 | 5 | 1 | 1502 | 626 | 2378 |

### LLM calls, tokens and cost

- Calls: 12 for 12 documents; outcomes: ok 11, not_found 1
- 0 blocked before anything was sent, 12 sent
- Tokens: 6136 in, 3468 out; per call sent: 511 in, 289 out
- Seconds per answered call: median 2.6
- Cost: a local model costs no fee per token. For an external model, run again with --price-in and --price-out (per million tokens).

