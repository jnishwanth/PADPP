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

# Part 2: Cleaning the text, and deciding how sensitive it is (Task 11)

Finding personal data is only half the job. The other half is to take it out of the text before anything leaves the machine. That is **cleaning**. It is done in `src/padpp/privacy/cleaner.py`, and it is the only way to make a `CleanText`, the one kind of text the LLM gateway (Task 12) will accept.

## One fake deed, before and after

This is `samples/deed_simple.pdf`. Every name and number in it is invented. The "after" is what the real finder and cleaner produced on it (shortened here). The rules for deeds are not built yet (Task 16), so nothing told the finder which values the rules read. It had to find them all by itself.

```
BEFORE
 Document No. 99570/2026                Book 1
 Thiru. Mohammed Irfan Shaikh, S/o. Abdul Gafoor Shaikh, aged about 50 years,
 residing at Flat B2, Vaigai Enclave, No. 106/2, Punnagai Street, Melur, Madurai -
 625106, holding PAN OSHDG8235O and Aadhaar No. 3841 2753 5946, hereinafter
 called "THE VENDOR" ...
 Thiru. V. B. Sawant, S/o. Bhaskar Sawant, aged about 62 years, residing at Flat
 B1, Vaigai Enclave, No. 131/3, Thendral Nagar 2nd Street, Perundurai, Erode - ...
 Plot No. 30-H, comprised in Survey No. 9780/14C, situated at Samayapuram Village ...

AFTER
 Document No. <NUMBER_1>                Book 1
 <PERSON_1>, S/o. <PERSON_2>, aged about 50 years,
 residing at <ADDRESS_1>, holding PAN <PAN_1> and Aadhaar No. , hereinafter
 called "THE VENDOR" ...
 <PERSON_3>, S/o. <PERSON_4>, aged about 62 years, residing at <ADDRESS_2>, holding PAN <PAN_2> ...
 Plot No. <PLOT_NO_1>, comprised in Survey No. <SURVEY_NO_1>, situated at <ADDRESS_3> ...
```

Things to notice:

- **Tokens.** A **token** is a stand-in such as `<PERSON_1>`. An LLM can still follow "`<PERSON_1>` sells to `<PERSON_3>`" without learning who they are. The real values go to the **vault**, which is encrypted and kept per document.
- **The Aadhaar number is simply gone.** `config/redaction.yaml` says an LLM never gets an Aadhaar number, not even as a token. The PAN becomes a token.
- **The weak spots are real.** This run also hid the words "Vendor" and "Purchaser" as if they were people (30 hidden people in all, several of them wrong), hid the document number and the amounts as unexplained numbers, and did not hide the place name "Manachanallur" at all. The first is a cost (an LLM sees less). The last is a miss. The numbers are hidden because the deed rules are not built yet: the pipeline passes the digits of the plain dates and amounts the rules read as `allowed`, so once Task 16 exists, those are not hidden.

## Why the same person keeps one token

`TokenBook` gives out the tokens, one book per document. "Murugan Selvaraj" and "M. Selvaraj" get the same token, and two different people never share one. The cleaner asks the book for a token for every value it hides, so the cleaned text and the fields of the result use the same tokens. A test (`test_relationships_survive_cleaning`) checks that "Murugan Selvaraj sells to Lakshmi. Murugan Selvaraj signs" becomes "`<PERSON_1>` sells to `<PERSON_2>`. `<PERSON_1>` signs".

## Why `<` and `>` are swapped

A document can print `<AADHAAR_1>` itself. If it stayed, nobody reading the cleaned text could tell our token from the document's. Worse, a document could print `<PERSON_1>` to confuse the gateway. So `neutralise` swaps `<` and `>` for the look-alikes `‹` and `›`, before anything else. They have the same length as the originals, so every position the finder reported stays right. The pipeline does it before the finder looks, and `clean` does it again by itself. The two checks overlap on purpose, and each has its own test.

## How sensitivity is decided

`decide_sensitivity` (in `privacy/sensitivity.py`) starts from the type of document: a notice is PUBLIC, a spreadsheet INTERNAL, a bill CONFIDENTIAL, a deed or an unknown document RESTRICTED. What was found can only raise it: a person in a notice makes it INTERNAL, a person in a spreadsheet makes it CONFIDENTIAL, and an Aadhaar or a PAN in any document makes it RESTRICTED. Amounts, extents, PIN codes and unexplained numbers do not raise a notice. A kind of value the table does not name counts as personal, so a new kind is on the safe side. A new document type that declares its own starting level uses that.

A street named after a person may lift a public notice to INTERNAL. That is the safe side, so we leave it.

## What happens when the models are missing

The finder is `ready` only if both models loaded. If not, the pipeline still reads the document, still hides the fields the rules read (their output is hidden by the redaction rules, not by the models), and still raises the level if the ID layer finds a PAN. But:

1. `clean` refuses to work (`DetectionUnavailable`), because the `Searched` it is given says the finder was not ready. Text that was only partly searched is not clean.
2. The result carries no cleaned text, and a warning `pii_detection_unavailable`.
3. Nothing can send that document's text to an LLM, because there is no `CleanText` to send.

## Which files to open first

1. `src/padpp/privacy/cleaner.py`: `clean`, `confirm_public`. `searched.py`: `search`, and why `clean` takes a `Searched` and not a flag. `neutralise.py`: the angle brackets.
2. `src/padpp/privacy/clean_text.py`: why you cannot make one outside `privacy/`, `is_genuine`, and why its originals never print. `fields.py`: what the rules tell the finder.
3. `src/padpp/privacy/sensitivity.py`: the table.
4. `src/padpp/pipeline.py`: the `clean` step (find, decide the level, clean the fields, clean the text).
5. `tests/privacy/test_cleaner.py` and `tests/test_pipeline.py` (the last third).

## How to try it

```
uv run pytest tests/privacy/test_cleaner.py tests/privacy/test_sensitivity.py -v
uv run pytest tests/test_pipeline.py -v
```

These use a small fake finder, so they need no models. The processing trace of a result (`processing_trace`, step `clean`) shows how many values were hidden, by kind. It never shows a value.

## What the panel might ask

- **Can anything else make a `CleanText`?** What is guaranteed: `privacy/` is the only code that makes one. The constructor needs a key only `privacy/` has, a test reads every other file for the key, for `CleanText(`, and for the tricks that skip a constructor (`object.__new__`, `__class__ =`, `object.__setattr__`), a subclass is refused, and the object is read-only. Every one made is also written in a private record, and `is_genuine(x)` says whether `x` is in it. The gateway (Task 12) calls it and refuses anything else. What is not guaranteed: Python cannot stop code in the same process that goes out of its way to tamper (it can build a look-alike object). The real line is that check at the gateway, plus the gateway's last scan of the finished prompt, which looks for every hidden value whatever object the text came in.
- **Could a later task claim "the models ran" when they did not?** No. `clean` and `confirm_public` do not take a `ready` flag or a list of findings. They take a `Searched`, which only `search` makes, from the finder itself, together with a fingerprint of the exact text it searched. Findings from another text, an empty list, and a hand-made `ready=True` are all refused. Same limit as above for code that goes out of its way.
- **What if somebody prints or saves a `CleanText` by mistake?** It holds the originals (for the gateway's last scan of a prompt) and every spelling it hid, so its `repr` and `str` show only a count, JSON refuses it, and pickle, copy and `__getstate__` refuse it.
- **Why not clean at the gateway?** The gateway accepts only a `CleanText`. If the cleaning were there, raw text would have to get that far first.
- **What does the LLM get for an Aadhaar number, a PAN or a name?** What `llm:` says in `config/redaction.yaml`: nothing, a token, or a token. The output the user sees follows `output:` of the same file.
- **Does an allowed number let an ID through?** No. `allowed` only changes what the safety net does with numbers that no detector explained. A number the ID layer recognises is hidden whatever is allowed. A test checks this. And only fields with no `kind` add to `allowed`: a personal amount (a sale price) or date is never let through, so "12,34,567" is hidden even when the rules read "1234567.00".
- **What if an Aadhaar is joined to a phone number or an email with no space?** The finder gives the whole stretch the most sensitive kind, here Aadhaar (Task 10). As a second line, the vault masks any run of twelve digits inside a value of any other kind, except a consumer number, which may be twelve digits on some boards. It does not use the check digit, because our fake Aadhaars fail it on purpose.
- **What if two people share a name?** The book gives them different tokens when it cannot tell. An extra token costs nothing. A wrong merge would mix two people up.
- **How many values are missed?** Task 10's numbers are the best figure we have: 1.5% of scored places missed by the finished finder, most of them in the spreadsheet. The leak rate of the whole system is measured at the end.
- **When are the models loaded?** When the worker starts, before it takes a job, so the first job's time limit does not include loading them. The web process never loads them.

# Part 3: When a model calls an ordinary word a person (16 Dec 2026)

## What went wrong

On the Mac, with the real models, almost every prompt was blocked by the gateway's last scan (the check that reads the finished prompt just before it is sent). So the LLM was never asked, and about 40 tests failed.

The cause was not the scan. The two name models (GLiNER and Chitragupta) sometimes tag an ordinary word as a person: "BESCOM" on a bill, "Vendor" and "Purchaser" in a deed, "Governor of Karnataka" and "Deputy Secretary to Government" in a notice. The word was hidden where the model found it but printed again elsewhere. The scan then saw a "hidden person" still in the prompt and blocked it, as it should. No real person's name was ever visible.

## The fix

`src/padpp/privacy/not_names.py` holds the words that are never a person's name on our documents:

- `not_name_words` in `config/languages/en.yaml`: the parties' roles (vendor, purchaser, buyer), offices (governor, secretary, registrar), and the small words between them (of, to, the),
- the `states` list in the same file,
- every word of each board's name and its `recognise` phrases in `config/boards/`, so a new board needs no extra step.

These words are cut off both ends of a model's PERSON finding. "Owner Nagarathna Shetty" becomes "Nagarathna Shetty": the label stays readable, the name is hidden. A finding with nothing left ("Governor of Karnataka") is dropped. The cut never passes a digit, so a number next to a label stays hidden. "Vendor Ramesh Kumar" still has "Ramesh Kumar" hidden, because those words are not on the list. Findings from the other layers (ID shapes, context words, values the rules read) are never dropped, and nor are a model's other kinds, such as an address.

The scan itself was not changed.

## Which files to open first

1. `src/padpp/privacy/not_names.py`
2. `PiiFinder._not_a_person` in `src/padpp/privacy/finder.py`
3. The tests at the end of `tests/privacy/test_finder.py`

## What the panel might ask

- **Could a real name slip through?** Only a name made entirely of words like "Vendor", "Governor" or "Karnataka". No person in our samples has such a name. A name after "S/o" or "Thiru" is found by the context layer, which this never touches. The last scan still checks for every value the rules read.
- **Why not hide every copy of whatever a model tags?** Then "Karnataka", "Government" and "BESCOM" would become tokens all through the text. The notice could never be PUBLIC, and its authority field would be lost.
- **Why not just scan less?** Because the scan is what catches a real name hidden in one place and missed in another. It was right to block.
- **Why not cut "Ward" off "Nagarathna Shetty Ward" too?** "Ward" is also a surname. Cutting it off "Sarah Ward" would show part of a name. So only words that are never a name are cut.

## Known limits, found on the Mac (left fail-safe on purpose)

Each of these hides too much or blocks a call. None lets a value through.

- A model's person can run over a line break into the next label ("Ward"). If that label is also a field's name, the scan blocks the call (the new-type test, EXT-1).
- On BESCOM bills both models tag a three-line "address" that crosses the page's columns and takes in the tariff cell, so the LLM cannot see "LT-1".
- Chitragupta sometimes tags the start of a meter-reading date as a date of birth. The rest of that date then looks like an unexplained number, and the scan blocks the call.

# Part 4: Areas of land (16 Dec 2026)

A deed's extent ("2,400 sq. ft.", "6 acres 3 guntas") says which plot it is, so it is hidden as a token (`EXTENT` in `config/redaction.yaml`). Until now only the deed's rules found it. With the rules switched off, as the leak test does on purpose, it reached the LLM.

The context layer now finds a figure followed by a unit of area, and any more that follow it ("6 Acres 3 Guntas" is one value). The units are `area_units` in `config/languages/en.yaml`. A dot in a unit may be left out, so "sq. ft." also matches "Sq.Ft". A number with no unit ("104 kWh", "Survey No. 45") is not touched.

Open first: `_extents` in `src/padpp/privacy/detectors/context.py`, and the area tests at the end of `tests/privacy/test_detectors.py`.

**What the panel might ask: is the size of a plot personal?** On its own, no. That is why it does not raise the document's level. But with the village and survey number it points to one plot and so to its owner. Hiding it costs nothing: the rules read it before the text is cleaned.

# Part 5: The office that issued a notice (16 Dec 2026)

A public circular should be PUBLIC: nothing personal in it, so it may go out as written. Ours was INTERNAL. GLiNER tagged the issuing office's address, "Karnataka Government Secretariat, Multi-storied Building, Bangalore", as an address, and an address counts as personal.

Now a document type can say that office addresses in it are public. Only the notice does (`office_addresses_are_public = True` in `src/padpp/doctypes/public_notice/handler.py`). In such a document, an address that a name model found is let go if it holds an office word from `office_words` in `config/languages/en.yaml` (secretariat, vidhana soudha, directorate, commissionerate, ministry).

Open first: `src/padpp/privacy/offices.py`, the check in `PiiFinder.find`, and the four office tests at the end of `tests/privacy/test_finder.py`.

**What the panel might ask**

- **What if a notice names a person's home?** Such an address holds none of these words, so it is still hidden and the notice is INTERNAL. An auction notice with a defaulter's address stays protected.
- **Why not "office" or "government"?** A home address can hold them: "12, Post Office Road", "Government Quarters". So they are left out on purpose.
- **Why only for notices?** A deed or a bill has no reason to print an office's address where a person's could be. There, hiding too much is the safe side.

## A law cited by its number

The circular cites "the Registration Act, 1908 (Central Act 16 of 1908)". Chitragupta tagged "16 of 1908" as a number, so the summary showed "Central Act <NUMBER_1>", and the circular could not go out as written.

`src/padpp/privacy/citations.py` lets go a model's number of the shape "16 of 1908" when a citation word comes right before it ("Act", "Act No.", "Section"). The words are under `citations` in `config/languages/en.yaml`. The same shape with no such word before it is still hidden, and so is anything the ID or context layers found.
