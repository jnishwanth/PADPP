# Page 4: Finding personal data

This page covers Milestone 4: the part that spots names, addresses and ID numbers in text. It is not yet wired into the upload pipeline. Task 11 does that. Here we build the finder and choose its parts by a benchmark.

## What it does

You give it the text of a document. It gives back a list of stretches of that text to hide, each with a kind (person, address, Aadhaar and so on). Nothing in it sends text anywhere. Everything runs on your machine.

```python
finder = build_finder(models_folder)
finder.find(text, known=[(Kind.PERSON, "Murugan Selvaraj")], allowed=frozenset({"190560"}))
```

- `known` are values the bill or deed rules already read. They are hidden wherever else they are printed, even in capitals or with a line break inside. The limits: a name part needs three letters, a name four, and any other value needs three letters and digits (and at least one digit if it is under four). A value shorter than that is not looked for, because it would match far too much.
- `allowed` are the digits of dates and amounts the rules recognised, so the safety net does not hide them.

## Why layers

A detector is any piece that looks at text and says "this part is personal". No single detector is good enough, and each fails in a different way. So we run several and hide anything **any** of them finds. This is the "fail closed" idea: when unsure, hide.

| Layer | What it is | Good at | Bad at |
|---|---|---|---|
| ID shapes (`id_shapes.py`) | Patterns and checksums from Task 5 | Aadhaar, PAN, phone, email, PIN code | Names, cards, bank accounts |
| Context (`context.py`) | Words that give a value away: "Consumer No", "A/c", "Card No", "UPI id", "Date of birth", "Survey No", "S/o", "residing at", "North by" | Names and addresses that have a label, IDs with a label | Anything with no label |
| GLiNER (`gliner_names.py`) | A model that finds any kind you name in plain English ("name", "location address") | Names and addresses with no label | Very long text, so we feed it in pieces |
| Chitragupta (`chitragupta_names.py`) | A model trained on Indian text | Indian names, addresses, PIN codes, and IDs of 18 kinds: Aadhaar, PAN, phone, card, bank account, UPI id, date of birth and more. It reads Hindi too | Some single letters of an ID (a partial hit). It hides a date that is a date of birth, and sometimes any date |
| Known values (`known.py`) | The values the rules already read | Finding the same value elsewhere | Anything the rules missed |
| Safety net (`leftovers.py`) | Any number of six digits or more, or in groups of three to five digits one space apart ("4111 1111 1111 1111"), and any code with four digits or more | An ID in a format nobody has seen | It hides harmless numbers too, unless `allowed` lists them |

New words to know:

- **NER** (named-entity recognition): a model that reads text and marks the names, places and so on.
- **GLiNER**: one NER model. You tell it which kinds to look for. We use `knowledgator/gliner-pii-large-v1.0`, licence Apache-2.0.
- **Chitragupta**: another NER model, `LatentAILabs/chitragupta-pii-indic`, licence Apache-2.0 (built on XLM-RoBERTa, which is MIT).
- **spaCy**: a general language toolkit with a smaller NER model. It was tested and lost, so its code is in `benchmarks/candidates/` and the service does not use it. Presidio installs the spaCy package as one of its own requirements, so it is on disk, but the service loads no spaCy model.
- **Presidio**: Microsoft's toolkit that runs several detectors and collects what they find. Ours join it through one small adapter (`presidio_engine.py`). We give it no NLP model and none of its own recognizers, so it cannot download anything and its own Aadhaar and PAN detectors are off. A second set-up, with Presidio's own recognizers (card with a checksum, email, phone, IBAN, IP, URL, vehicle registration, voter ID and passport), was measured too and is in the table.

## When two layers disagree

They rarely agree on where a value starts and ends. So findings that overlap or touch are hidden as one stretch. The stretch takes the kind of the most specific layer: IDs, then known values, then context, then names. A PIN code inside an address never decides the kind, so the stretch stays an address. When several ID pieces meet (such as a phone number written right against an Aadhaar), the most sensitive kind names the stretch, not the longest. The order is `id_kind_order` in `config/tools.yaml`: Aadhaar first, then PAN, GSTIN, IFSC, phone, email and the bill numbers. This holds whichever layer found the piece, because a model also finds Aadhaar numbers, and it matters because the kind sets how the value is masked and kept in the vault.

## The benchmark and why the winner won

`benchmarks/pii_detectors.py` states its rule before the numbers (see the top of the file). We ran eight set-ups on 160 texts (all eight fake templates, seeds 1 to 10, clean and with OCR-style errors). Every set-up also has our ID shapes. The context layer and the safety net are not in any of them: the benchmark compares the detectors only.

| Setup | Values missed | Other words wrongly hidden | Peak memory | Probes hidden |
|---|---|---|---|---|
| spaCy only | 33.7% | 2.20% | 1.1 GB | none |
| GLiNER only | 19.8% | 2.14% | 3.9 GB | none |
| Presidio with spaCy and GLiNER | 19.5% | 3.69% | 5.0 GB | none |
| Chitragupta only | 9.4% | 2.97% | 2.2 GB | all four |
| **GLiNER with Chitragupta** | **6.2%** | **4.18%** | **6.1 GB** | all four |
| All three | 5.6% | 5.71% | 7.2 GB | all four |
| Presidio's built-ins with spaCy and GLiNER | 18.7% | 4.26% | 5.5 GB | card only |
| Presidio's built-ins with GLiNER | 19.1% | 2.71% | 4.4 GB | card only |

"Probes" are four values a reviewer found the first version leaving visible: a card number, a bank account, a UPI id and a date of birth (detectors and ID shapes only, no safety net).

The rule: fewest missed values; among those within 1 point, fewest wrongly hidden; then least memory. "All three" missed 0.6 point fewer than the winner, which is within 1 point, and wrongly hid more, so GLiNER with Chitragupta wins. **The winner did not change after the first review.** The first run was unfair to Chitragupta (its ID tags were thrown away, so it hid 84% of IDs and missed 18% of values), and to spaCy (it read the text whole). After fixing both, Chitragupta is clearly the strongest single model (9.4% missed against GLiNER's 19.8%), and the two together beat it by 3.2 points. Presidio's own recognizers add only the card number, a checksummed pattern. They cost memory (Presidio loads torch) and wrongly hide more, and they miss a bank account, a UPI id and a date of birth.

Costs, stated plainly: the winner wrongly hides 4.18% of other words (it rose from 2.39% once its ID tags were kept: it hides a date that looks like a date of birth, such as a deed's registration date, and some single letters of an ID), and needs 6.1 GB of memory and 1.3 seconds per page on an M5 Pro. Its detectors alone hid 63.8% of addresses and 97.6% of IDs; the context layer, which the benchmark leaves out, fills in the rest of the addresses (side-by-side boxes, an address after "S/o", spreadsheet cells).

**The finished finder** (all layers, on the same texts, `uv run --group benchmarks python -m benchmarks.finished_finder`) missed 56 of 6,422 values (0.9%): 22 phone numbers in the error-added spreadsheet, 17 names, 16 addresses and 1 Aadhaar. Without the spreadsheet: 27 of 2,130 (1.3%). The context rules were written while looking at these same fake documents, so this is the best case and not a promise about real ones. Without an `allowed` list the safety net also hides every date and amount: 9.5% of other words are hidden in that scoring. Task 11 must pass the digits of the dates and amounts the rules recognised.

## Which files to open first

1. `src/padpp/privacy/finder.py`: `PiiFinder.find`, `_settle` (the overlap rule) and `build_finder`.
2. `src/padpp/privacy/detectors/context.py` and `config/languages/en.yaml`: the words it looks for.
3. `src/padpp/setup_models.py`: how models are fetched once and the libraries set to offline.
4. `benchmarks/results/pii_detectors.md`: the table, and `scripts/prove_checks.py`: the list of checks, each removed in turn to show its test fail.
5. `tests/privacy/test_finder.py` and `test_detectors.py`.

## How to try it

```
uv run padpp                          # fetches the models on first start (about 4 GB)
uv run pytest tests/privacy -v        # the finder and detector tests
uv run --group benchmarks python -m benchmarks.pii_detectors   # rerun the benchmark
```

The tests that need the models skip if the `models/` folder is empty. Set `PADPP_MODELS_FOLDER` to use another folder.

## What the panel might ask

- **Why not just one good model?** Each misses different things. Two models beat the best single one (Chitragupta) by 3.2 points of values missed.
- **Can text leave the machine?** No. The detectors load from `models/` only. After the models are fetched, `HF_HUB_OFFLINE` and `TRANSFORMERS_OFFLINE` are set. A test loads each model offline with an empty cache to prove no hidden download happens. Only `setup_models.py` imports a network library.
- **What if a model is missing?** `finder.ready` is False. It is True only when every model named in `config/tools.yaml` loaded (and the file names at least one). The service logs it (a code, no text) and carries on, but later tasks send nothing to an LLM.
- **Can a long text slip through unread?** Each model reads only so much (512 tokens for Chitragupta, 768 words for GLiNER) and silently drops the rest. A piece over the limit is cut again into two halves that overlap, so no text goes unscanned, and a test shows the loss without the cut.
- **Does the output stay JSON?** Yes. Loading a model draws a progress bar and torch prints a note; both are switched off, and a test checks that every line is JSON.
- **Could a model file run code?** GLiNER's weights are an older format that can. GLiNER loads them with `weights_only=True`, which reads numbers only. A test checks that flag. Chitragupta ships safetensors, numbers only, and we download no Python files from its repository.
- **What about licences?** Both models are Apache-2.0, read from their model cards and the LICENSE file at the pinned revisions. Chitragupta's base, XLM-RoBERTa, is MIT. GLiNER's DeBERTa base is MIT.
- **Why does the spreadsheet matter so much?** It holds 4,292 of the 6,422 scored places (both the clean and the error-added copy), so it moves every total. Without it the winner misses 4.6% of values, not 6.2%.
- **What does "wrongly hidden" cost?** A hidden harmless word costs a field the rules may still fill in. A missed name reaches an LLM.
