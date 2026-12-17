# Bill layouts the rules were not written for

Ten one-page electricity bills, each in the style of a different board (MSEDCL, TSSPDCL, KSEB,
PVVNL, WBSEDCL, Tata Power-DDL, APSPDCL, Torrent Power, CESC, DHBVN), with an answer file each.
They were made on 17 Dec 2026 by a separate agent (Claude Sonnet) that read only the brief and
`docs/test-data.md`, never the code, the config or the other samples. Every value is fake under
`docs/test-data.md`'s rules; each page says "SYNTHETIC SAMPLE - NOT A REAL BILL". The layouts vary
on purpose: label and value on one line, label above value, boxed grids, two columns, tables,
dates and amounts written several ways, and a few traps (energy slab rows beside the energy total,
a second amount payable after the due date).

**Dev and test.** Before any of them existed, the split was fixed: `01` to `05` are **dev**, `06`
to `10` are **test**. Fixes were made only by looking at why dev bills missed fields, and only
general ones (a label any board could print, a layout rule). Test bills and the held-out bill
(`samples/heldout/`) were measured before and after, and never diagnosed. They were measured a
second time after one more change found by code review (the state is now read from the service
address before the letterhead); the numbers did not move.

**Run it:** `uv run python -m evaluation.layouts` (needs the models; rules only). It prints every
field for the dev bills and only totals for the test bills and the held-out bill. With
`--with-llm` it runs the bills a second time with the local model in `PADPP_LOCAL_LLM_URL` and
`PADPP_LOCAL_LLM_MODEL`, which is asked for the fields the rules missed, and prints the worst
share of personal values readable in any prompt (0 is the only pass).

**Results** (rules only, the same scorer before and after):

| Set | Before | After |
|---|---|---|
| Dev, 01-05 | 49 of 85 | 82 of 85 |
| Test, 06-10 | 44 of 85 (52%) | 58 of 85 (68%) |
| Held-out bill | 12 of 17 | 14 of 17 |

`make_bills.py` made the PDFs and answer files. It uses fonts that come with macOS.
