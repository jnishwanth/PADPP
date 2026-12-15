# Page 4: Finding personal data

This page covers Milestone 4: the part that spots names, addresses and ID numbers in text. It is not yet wired into the upload pipeline. Task 11 does that. Here we build the finder and choose its parts by a benchmark.

## What it does

You give it the text of a document. It gives back a list of stretches of that text to hide, each with a kind (person, address, Aadhaar and so on). Nothing in it sends text anywhere. Everything runs on your machine.

```python
finder = build_finder(models_folder)
finder.find(text, known=[(Kind.PERSON, "Murugan Selvaraj")], allowed=frozenset({"190560"}))
```

- `known` are values the bill or deed rules already read. They are hidden everywhere else they are printed, even in capitals or with a line break inside.
- `allowed` are the digits of dates and amounts the rules recognised, so the safety net does not hide them.

## Why layers

A detector is any piece that looks at text and says "this part is personal". No single detector is good enough, and each fails in a different way. So we run several and hide anything **any** of them finds. This is the "fail closed" idea: when unsure, hide.

| Layer | What it is | Good at | Bad at |
|---|---|---|---|
| ID shapes (`id_shapes.py`) | Patterns and checksums from Task 5 | Aadhaar, PAN, phone, email, PIN code | Names |
| Context (`context.py`) | Words that give a value away: "Consumer No", "S/o", "residing at", "North by" | Names and addresses that have a label, IDs with a label | Anything with no label |
| GLiNER (`gliner_names.py`) | A model that finds any kind you name in plain English ("name", "location address") | Names and addresses with no label | Very long text, so we feed it in pieces |
| Chitragupta (`chitragupta_names.py`) | A model trained on Indian text | Indian names, addresses and PIN codes | IDs, which we leave to our own rules |
| Known values (`known.py`) | The values the rules already read | Finding the same value elsewhere | Anything the rules missed |
| Safety net (`leftovers.py`) | Any long number or code nobody explained | An ID in a format nobody has seen | It hides harmless numbers too, unless `allowed` lists them |

New words to know:

- **NER** (named-entity recognition): a model that reads text and marks the names, places and so on.
- **GLiNER**: one NER model. You tell it which kinds to look for. We use `knowledgator/gliner-pii-large-v1.0`, licence Apache-2.0.
- **Chitragupta**: another NER model, `LatentAILabs/chitragupta-pii-indic`, licence Apache-2.0 (built on XLM-RoBERTa, which is MIT).
- **spaCy**: a general language toolkit with a smaller NER model. It was tested and lost, so it lives in `benchmarks/candidates/`.
- **Presidio**: Microsoft's toolkit that runs several detectors and collects what they find. Ours join it through one small adapter (`presidio_engine.py`). We give it no NLP model and none of its own recognizers, so it cannot download anything and its own Aadhaar and PAN detectors are off.

## When two layers disagree

They rarely agree on where a value starts and ends. So findings that overlap or touch are hidden as one stretch. The stretch takes the kind of the most specific layer: IDs, then known values, then context, then names. A PIN code inside an address never decides the kind, so the stretch stays an address.

## The benchmark and why the winner won

`benchmarks/pii_detectors.py` states its rule before the numbers (see the top of the file). We ran six setups on 160 texts (all eight fake templates, seeds 1 to 10, clean and with OCR-style errors).

| Setup | Values missed | Other words wrongly hidden | Peak memory |
|---|---|---|---|
| spaCy only | 34.7% | 1.49% | 1.1 GB |
| GLiNER only | 19.8% | 2.14% | 3.9 GB |
| Presidio with spaCy and GLiNER | 19.5% | 3.10% | 5.0 GB |
| Chitragupta only | 18.1% | 1.17% | 2.9 GB |
| **GLiNER with Chitragupta** | **14.9%** | **2.39%** | **6.8 GB** |
| All three | 14.4% | 3.30% | 7.9 GB |

The rule: fewest missed values; among those within 1 point, fewest wrongly hidden; then least memory. "All three" missed 0.5 point fewer than the winner, which is within 1 point, and wrongly hid more, so GLiNER with Chitragupta wins. This differs from the design's starting pick (Presidio with spaCy and GLiNER), because spaCy added memory and wrong hits and almost no catches. The honest weak spots are in `docs/build-log.md`: the table is dominated by the spreadsheet (see below), and even without it the winner misses 8.0% of values in this scoring.

## Which files to open first

1. `src/padpp/privacy/finder.py`: `PiiFinder.find`, `_settle` (the overlap rule) and `build_finder`.
2. `src/padpp/privacy/detectors/context.py` and `config/languages/en.yaml`: the words it looks for.
3. `src/padpp/setup_models.py`: how models are fetched once and the libraries set to offline.
4. `benchmarks/results/pii_detectors.md`: the table.
5. `tests/privacy/test_finder.py` and `test_detectors.py`.

## How to try it

```
uv run padpp                          # fetches the models on first start (about 4 GB)
uv run pytest tests/privacy -v        # the finder and detector tests
uv run --group benchmarks python -m benchmarks.pii_detectors   # rerun the benchmark
```

The tests that need the models skip if the `models/` folder is empty. Set `PADPP_MODELS_FOLDER` to use another folder.

## What the panel might ask

- **Why not just one good model?** Each misses different things. The numbers above show two models beat one by about 5 points.
- **Can text leave the machine?** No. The detectors load from `models/` only. After the models are fetched, `HF_HUB_OFFLINE` and `TRANSFORMERS_OFFLINE` are set. A test loads each model offline with an empty cache to prove no hidden download happens. Only `setup_models.py` imports a network library.
- **What if a model is missing?** `finder.ready` is False. The service logs it (a code, no text) and carries on, but later tasks send nothing to an LLM.
- **Could a model file run code?** GLiNER's weights are an older format that can. GLiNER loads them with `weights_only=True`, which reads numbers only. A test checks that flag. Chitragupta ships safetensors, numbers only, and we download no Python files from its repository.
- **What about licences?** Both models are Apache-2.0, read from their model cards and the LICENSE file at the pinned revisions. Chitragupta's base, XLM-RoBERTa, is MIT. GLiNER's DeBERTa base is MIT.
- **Why does the spreadsheet matter so much?** It holds 4,292 of the 6,422 scored places (both the clean and the error-added copy), so it moves every total. Without it the winner misses 8.0%, not 14.9%.
- **What does "wrongly hidden" cost?** A hidden harmless word costs a field the rules may still fill in. A missed name reaches an LLM.
