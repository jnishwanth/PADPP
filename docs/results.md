# Measured results

I measured these on my Mac (48 GB), with the models, on 16 Dec 2026.

- **Tests:** with the models, 3,431 passed, 0 failed, 1 skipped and 4 expected failures (the BESCOM
  tariff limit, DESIGN.md §7, and the three unseen-classification misses below), in 16 minutes.
  `--fast` (no NER models) runs in about 1.5 minutes on 8 workers; the tests that need the models
  skip with a reason.
- **Requirements:** 53 of 61 are met with the models. The other eight: DOC-1 to DOC-6 are met by
  documents (checked by review, not by a test); image redaction (PII-6, a bonus) is not built;
  GW-4 shows "KNOWN LIMIT" because the strict-xfail test of the BESCOM tariff limit carries its
  tag. GW-4's three checking tests pass.
- **Field accuracy:** 97.3% with rules only (1,817 of 1,867 fields) and 97.4% with Qwen (1,819 of
  1,867), over 81 documents: 80 synthetic ones (seeds 101 to 110 of 8 templates, 97.6%, 1,805 of
  1,850) and the held-out bill. The document type was right in 81 of 81. The weakest was the
  5-page scanned deed (92.5%). The synthetic documents come from the same generator the rules
  were written for. So this measures the rules on layouts they know, not on real documents.
  The held-out bill (made by an independent agent, a layout the rules never saw) scored 12 of 17
  with rules only and 14 of 17 with the LLM when REPORT.md was made; it now scores 14 of 17 with
  rules only (below).
- **Bills in layouts the rules never saw** (`samples/layouts/`, ten boards, made by an agent that
  never saw the code, split into dev and test before they existed). Rules only, same scorer before
  and after: the five test bills went from 44 to **58 of 85 fields (52% to 68%)**, the held-out
  bill from 12 to 14 of 17; fixes came from the dev bills only. REPORT.md predates this.
- **Classifying documents it was never tuned on:** 17 of 20 (`samples/unseen/`, written by an
  agent that saw only the brief, never the code or the keyword lists). Bills from six other
  boards: 4 of 6. Sale deeds in four state styles and a gift deed: 5 of 5. Rental agreement,
  encumbrance certificate, water and gas bills, an email and a bank statement: 6 of 6 `UNKNOWN`.
  Public documents: 2 of 3. All three misses land on a stricter level: a heavily OCR-garbled bill
  and a 9-line SMS bill are `UNKNOWN` (RESTRICTED), and a tariff order is read as a bill
  (CONFIDENTIAL). No private document was typed public. I left the keywords as they were, so
  the set stays unseen. `tests/classify/test_unseen_documents.py` keeps the misses as strict xfails.
- **Finding personal data:** recall 99.97% (3,487 of 3,488 values; one PAN was missed). Precision
  is 95.7% for people and IDs, and 85.6% over every kind. In the detector benchmark, on harder and
  more varied texts, only 63.8% of addresses were hidden.
- **Leaks:** no document had a personal value in a prompt that was sent (12 prompts sent, none blocked).
- **Time per document (median):** 1.4 s for a notice (4.3 s with the LLM summary), 1.4 to 1.5 s
  for a digital bill, 2.4 s for a scanned bill, 3.7 s for a 3-page deed, 5.2 s for a spreadsheet,
  10.3 s for a 5-page scanned deed.
- **LLM:** I ran the evaluation with Qwen4-35B-A3B (Q6_K) on Splash. It was asked 12 times, and
  all 12 prompts were sent (511 tokens in, 289 out per call). Ten were notice summaries (all ten
  written, sent as public text after the detectors found nothing personal), one filled nothing
  for a deed, and one filled two fields of the held-out bill (12 to 14 of 17). On the synthetic
  documents the numbers with and without the LLM are the same, because the rules fill almost
  every field.

The full numbers are in [evaluation/REPORT.md](../evaluation/REPORT.md). Bill layouts are in
[samples/layouts/README.md](../samples/layouts/README.md).
