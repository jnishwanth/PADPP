# Decision: which detectors find personal data

**Decided:** 15 Dec 2026, by Nish, after seeing the table below.
**Choice:** GLiNER PII + Chitragupta, run inside Presidio together with our own ID-shape, context and known-value layers.
**Replaces:** the design's starting pick, Presidio with spaCy and GLiNER (the design draft that DESIGN.md came from).
**Update, 16 Dec 2026:** Presidio was later removed as the frame. With spaCy and its own recognizers out, it only passed calls through; the finder now runs the detectors itself, with identical findings on these 160 texts (DECISIONS.md).

## In one paragraph

Presidio runs every layer. Most layers are our own rules: ID shapes, label words such as "S/o" and "residing at", and values the rules already read. Two small models spot names, addresses and IDs that no rule can predict. We tried six mixes of models on 160 fake documents. With Chitragupta in the mix, about 6 in 100 personal values were missed. Without it, about 19 in 100 were (about 5 against 12 if the spreadsheet is left out). That gap is why we use it, even though it is a young model.

## Words used here

- **Detector**: one way of spotting personal data. A rule or a model.
- **Presidio**: Microsoft's free toolkit for finding personal data. It runs all the detectors and joins their results. It is the frame, whatever models we pick.
- **GLiNER PII**: a model that finds any kind of thing you name ("name", "address") in text.
- **Chitragupta**: a model trained to tag Indian personal data: names, addresses, Aadhaar, PAN, bank accounts and more.
- **spaCy**: a general language toolkit. Its name finder is Presidio's default.
- **Presidio's own recognizers**: rules that ship with Presidio, such as credit cards (with the card checksum), emails, phone numbers and Indian vehicle, voter and passport numbers.
- **Missed**: a personal value with at least one word left visible.
- **Wrongly hidden**: an innocent word covered by mistake. This is safe, but it gives an LLM less to work with.

## How it was measured

The rule for picking a winner was written and committed before anything was measured (commit `4644788`, in `benchmarks/pii_detectors.py`). In short:

1. Fewest missed values wins.
2. If others are within 1 point, the one that wrongly hides the fewest words wins.
3. If still within 0.5 point, the one using the least memory wins.

- **Documents:** all eight fake templates (two bills, a scanned bill, three deeds, a spreadsheet and a notice), seeds 1 to 10, each read clean and with OCR-style errors added: 160 texts. All made up; no real document was used.
- **What counts:** 6,422 printed personal values (names, addresses and IDs) and 73,626 other words.
- **Same input for all:** every candidate read the same 1,200-character pieces, and our ID-shape rules ran on top of each.
- **Run it again:** `uv run --group benchmarks python -m benchmarks.pii_detectors`. The full results are in `benchmarks/results/pii_detectors.md` and `.json`.

## The result (re-run, 15 Dec 2026)

| Candidate | Values missed | Names hidden | Addresses hidden | IDs hidden | Other words wrongly hidden | Seconds per page | Peak memory |
|---|---|---|---|---|---|---|---|
| spaCy only | 33.7% | 49.7% | 4.1% | 83.7% | 2.20% | 0.02 | 1.1 GB |
| GLiNER only | 19.8% | 90.0% | 41.3% | 83.9% | 2.14% | 0.89 | 3.9 GB |
| Presidio with spaCy and GLiNER (the design's starting pick) | 19.5% | 90.7% | 42.6% | 84.0% | 3.69% | 0.91 | 5.0 GB |
| Presidio's own recognizers with GLiNER | 19.1% | 90.0% | 41.3% | 85.0% | 2.71% | 0.89 | 4.4 GB |
| Presidio's own recognizers with spaCy and GLiNER | 18.7% | 90.7% | 42.6% | 85.1% | 4.26% | 0.91 | 5.5 GB |
| Chitragupta only | 9.4% | 97.1% | 40.7% | 97.6% | 2.97% | 0.44 | 2.2 GB |
| **GLiNER with Chitragupta (chosen)** | **6.2%** | **98.9%** | **63.8%** | **97.6%** | **4.18%** | **1.33** | **6.1 GB** |
| All three | 5.6% | 99.0% | 68.0% | 97.7% | 5.71% | 1.35 | 7.2 GB |
| ID-shape rules alone (for reference) | 45.8% | 0% | 0% | 83.6% | 0.08% | 0.00 | none |

**Applying the rule:** "All three" missed the fewest (5.6%). GLiNER with Chitragupta is within 1 point (6.2%), and wrongly hides fewer words (4.18% against 5.71%), so it wins on rule 2.

**Four test values only Chitragupta caught.** A card number, an unlabelled bank account, a UPI id and a date of birth were each written into a sentence. Every candidate with Chitragupta hid all four. Presidio's own card rule caught the card only. spaCy and GLiNER caught none.

**Where the gap comes from.** IDs: without Chitragupta about 85% were hidden, with it 97.6%. Names: about 90% against 98.9%. The results do not break IDs down by kind, so we cannot yet say which IDs it adds.

**The spreadsheet carries a lot of the values**, so it weighs heavily in the totals. Without it, values missed are:
- GLiNER with Chitragupta: 4.6%;
- Presidio's own recognizers with GLiNER: 12.3%;
- Presidio with spaCy and GLiNER: 12.2%;
- Chitragupta only: 12.4%.

So the chosen mix still misses less than half as many, but on bills, deeds and notices alone Chitragupta by itself is no better than GLiNER by itself. The two together are what wins.

## The first run, and why it was redone

The first run (also 15 Dec) picked the same winner, but a review found two faults:

- Our code kept only Chitragupta's names and addresses, and threw away its IDs.
- spaCy read the whole text instead of the same pieces as everyone else.

With those faults, GLiNER with Chitragupta missed 14.9%, and Presidio with spaCy and GLiNER missed 19.5%. Both faults were fixed and everything was run again. The rule itself was not changed. The two "Presidio's own recognizers" candidates were added in the re-run, at Nish's request.

## Why the design's earlier pick changed

The design chose Presidio with GLiNER on trust. An earlier, smaller test (about 200 names) put the top mixes within one to three names of each other, too close to call. The full benchmark is larger, and it scores IDs and addresses as well as names. There the gap is not close: 6.2% missed against 19.5%.

## Risks we accept, and what limits them

- **A young model.** When the design was written, Chitragupta was about seven weeks old, with about 400 downloads. What limits it:
  - we pin one exact version (revision `ad42bda`);
  - its weights are in safetensors, a format that holds only numbers and cannot run code;
  - it is loaded with remote code switched off, and only from our own models folder;
  - its licence is Apache-2.0.
- **Memory and download.** About 6 GB of memory while running. On first start it downloads about 3.8 GB: Chitragupta 2.1 GB, GLiNER 1.6 GB and the OCR models (30 MB). spaCy, which lost, is not downloaded. A small laptop may struggle.
- **More innocent words hidden.** 4.18%, against 2.71% for the lightest Presidio mix. This is the safe side, but an LLM gets less context.
- **Swapping back is one line** in `config/tools.yaml`, if a later test says so.
- **Other layers still stand.** Known values, label words, the final scan in the gateway, and deeds kept local all catch what one model misses.

## What these numbers do not prove

- The documents are fake, and we wrote the generator. The names come from our own lists.
- The scanned documents were scored from their digital text, not from OCR.
- English only.
- These figures are for the detector layers alone. The finished finder adds the label words and the values the rules read. On the same 160 texts it missed 56 of 6,422 values (0.9%); see `benchmarks/finished_finder.py`. That is a best case, because the label rules were written while looking at these same fake documents. The final evaluation (evaluation/REPORT.md) measures the finished system on new seeds of the same generator, and on one held-out bill made by an independent agent; it is the better guide, but still not real documents.
- Part of the 4.18% wrongly hidden comes from Chitragupta tagging some ordinary dates as dates of birth. Those stay hidden even when the rules recognise the date.

## How the choice held up (16 Dec 2026, after the submission tag)

The choice was not changed. In the final evaluation (81 documents, evaluation/REPORT.md) the finished
finder hid 3,487 of 3,488 personal values (99.97%; one PAN missed) and 95.7% of what it hid as
PERSON, ADDRESS, AADHAAR, PAN, PHONE or EMAIL was personal. The benchmark's address weakness (63.8%) still
stands as the guide for varied text; the evaluation's 100% is on the generator's own addresses.
