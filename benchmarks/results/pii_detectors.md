# pii_detectors

Run on 2026-12-15. Machine: macOS-27.2.1-arm64-arm-64bit-Mach-O, arm64, Python 3.13.14.

**Rule, written before the run**

Documents: all eight templates in synthetic/ (two bills, a scanned bill, three deeds, a
spreadsheet and a notice), seeds 1 to 10. Every document is used twice: as the text of the
document, and again with OCR-style errors added (letters misread as digits and the reverse, and
spaces lost). 160 texts. The text is the whole document in one piece, as the service will give
it to the detectors. The scanned bill and the scanned deed are read from the digital page they
were drawn from, because the OCR of Task 15 does not exist yet.

Every candidate sees the same text, cut in the same pieces (1,200 characters, each starting 800
after the last, line breaks turned into spaces), and the ID-shape rules run on top of it.

What must be hidden: every place a value of `truth.pii` is printed, if its kind is a name
(PERSON), an address (ADDRESS) or an ID (AADHAAR, PAN, GSTIN, IFSC, PHONE, EMAIL, PINCODE,
CONSUMER_NO, METER_NO). The other kinds (PLACE, SURVEY_NO, PLOT_NO, EXTENT, AMOUNT) are hidden in
the service from what the rules already read, not by a detector, so they are not scored.
A value that two documents print the same way counts once for each place. A printed value is
found in the text word by word (a word is a run of letters and digits), in order, across line
breaks and past words of another box on the same lines. Words with fewer than three letters or
digits (initials, "No") count neither way.

"Fully hidden": every word of the value is covered, letter for letter, by something the
candidate found, of any kind. "Missed" is a value that is not fully hidden.

"Other words wrongly hidden": the share of words of the text that belong to no value of
`truth.pii` (of any kind) and have at least one letter covered. The lookalikes (the board's own
IFSC, an invoice number, a document number) are other words: hiding one is over-hiding, not a
catch.

Winner:
1. The candidate with the fewest missed values wins.
2. If other candidates are within 1 point of its share of missed values, the one with the
   lowest share of other words wrongly hidden wins.
3. If several are within 0.5 point of that lowest share, the one with the least memory wins.

Memory is the peak memory of a fresh process that loads the candidate's detectors and reads
every text (the sum, for a candidate made of several). Seconds per page are reported and take no
part in the choice, nor do the shares per kind, the share of address words, or any figure measured
on the clean text alone.

| candidate | values missed | names hidden | addresses hidden | IDs hidden | other words wrongly hidden | seconds per page | peak memory, MB | (not in the rule) address words hidden | (not in the rule) C1 probes hidden by the detectors and ID shapes | (not in the rule) values missed, clean text only | (not in the rule) values missed, without the spreadsheet |
|---|---|---|---|---|---|---|---|---|---|---|---|
| spaCy only | 2166 of 6422 (33.7%) | 49.7% | 4.1% | 83.7% | 2.20% | 0.02 | 1098 | 54.6% | none | 31.8% | 43.1% |
| GLiNER only | 1274 of 6422 (19.8%) | 90.0% | 41.3% | 83.9% | 2.14% | 0.89 | 3923 | 51.4% | none | 17.7% | 12.5% |
| Presidio with spaCy and GLiNER | 1250 of 6422 (19.5%) | 90.7% | 42.6% | 84.0% | 3.69% | 0.91 | 5020 | 75.4% | none | 17.4% | 12.2% |
| Chitragupta only | 603 of 6422 (9.4%) | 97.1% | 40.7% | 97.6% | 2.97% | 0.44 | 2164 | 76.7% | card, bank account, UPI id, date of birth | 8.9% | 12.4% |
| GLiNER with Chitragupta | 397 of 6422 (6.2%) | 98.9% | 63.8% | 97.6% | 4.18% | 1.33 | 6087 | 83.8% | card, bank account, UPI id, date of birth | 5.5% | 4.6% |
| All three | 360 of 6422 (5.6%) | 99.0% | 68.0% | 97.7% | 5.71% | 1.35 | 7185 | 91.8% | card, bank account, UPI id, date of birth | 4.9% | 4.3% |
| Presidio built-ins with spaCy and GLiNER | 1201 of 6422 (18.7%) | 90.7% | 42.6% | 85.1% | 4.26% | 0.91 | 5464 | 75.6% | card | 16.6% | 12.0% |
| Presidio built-ins with GLiNER | 1225 of 6422 (19.1%) | 90.0% | 41.3% | 85.0% | 2.71% | 0.89 | 4366 | 51.5% | card | 16.9% | 12.3% |
| ID shapes alone (for reference, not a candidate) | 2939 of 6422 (45.8%) | 0.0% | 0.0% | 83.6% | 0.08% | 0.00 | 0 | 11.8% | none | 44.2% | 68.3% |

**Winner: GLiNER with Chitragupta.** Versions: presidio-analyzer 2.2.366, spacy 3.8.21, gliner 0.2.30, torch 2.15.0, transformers 5.22.2. Models: en_core_web_lg 3.8.0, knowledgator/gliner-pii-large-v1.0 at f847f54, LatentAILabs/chitragupta-pii-indic at ad42bda. 160 texts. 6422 values, 73626 other words. 0 scored values were printed nowhere in the text (for example, split across two columns) and are in no total.
