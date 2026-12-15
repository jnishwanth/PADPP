"""Which detectors should find names and addresses in the service?

Run with `uv run --group benchmarks python -m benchmarks.pii_detectors`.

Written before the first run. The rule below is the whole of how a winner is chosen. The code
that measures it is added after this file is committed, and the rule is not changed to suit a
result. If it turns out to be wrong, a later commit says so and why.

Candidates (each one also has our ID-shape rules, which every setup of the service has, so they
do not decide anything):
  1. spaCy only                 (en_core_web_lg: PERSON, GPE, LOC and FAC)
  2. GLiNER only                (knowledgator/gliner-pii-large-v1.0)
  3. Presidio with spaCy and GLiNER
  4. Chitragupta only           (LatentAILabs/chitragupta-pii-indic)
  5. GLiNER with Chitragupta
  6. All three: Presidio with spaCy and GLiNER, plus Chitragupta

Presidio only passes on what the detectors it holds find, and the service hides anything any
layer finds. So the Presidio rows are computed from the spans of the detectors they hold, and a
test in tests/privacy checks that the live Presidio engine hides the same characters.
"""

RULE = """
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
""".strip()
