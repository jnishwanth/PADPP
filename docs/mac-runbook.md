# Finishing on the Mac: what only your machine can run

The cloud machine that worked on `duet/finish` could not download the models (Hugging Face and
ModelScope were blocked) and has no Splash. So everything below is **not yet run**. Run it in
this order. Each step says what to look for.

## 1. Get the branch

```sh
cd ~/path/to/PADPP          # your existing clone
git fetch origin
git switch duet/finish      # Tasks 12, 13, 14, 16 and 18 merged onto main, plus Task 20 code
git pull
```

## 2. Lock and install

`uv.lock` was edited by hand (httpx2 moved from the dev group to the main dependencies), because
`uv lock` could not reach download.pytorch.org from the cloud machine.

```sh
uv lock                     # should change nothing, or only tidy uv.lock; commit it if it changes
uv sync
```

## 3. Fetch the models (once)

Starting the service once fetches GLiNER, Chitragupta and the OCR models into `models/`.

```sh
uv run padpp                # wait for "started" in the log, then Ctrl-C
ls models                   # gliner-pii-large-v1.0, chitragupta-pii-indic and the OCR files
```

## 4. Run every test, with the models

```sh
uv run pytest --requirements -q
```

What was seen without models on Linux (so the numbers will differ on your Mac):

- 3013 passed, 44 failed before the Task 14 marks came off. Most failures were tests that need
  the models (names in bills, spreadsheets and notices are found only by GLiNER and Chitragupta)
  or the PDF sandbox tests, which also fail on `main` on Linux.
- Look first at any failure in `tests/acceptance/test_gateway.py` and
  `tests/acceptance/test_privacy.py`: those are the LEAK-1, GW-2 and PII-3/PII-5 proofs.
- The Task 14 acceptance tests lost their `@pending` marks on duet/finish. 20 of them could not
  pass here only because the name-finding models were missing (see docs/build-log.md, last
  entry). On the Mac they must pass; a failure there is real and worth a look before you submit.

## 5. Start Splash and run the evaluation (Task 20)

Start Splash with Qwen4-35B-A3B the way you usually do, note its URL and model name, then:

```sh
export PADPP_LOCAL_LLM_URL=http://127.0.0.1:8000/v1     # your Splash address
export PADPP_LOCAL_LLM_MODEL=<the model name Splash shows>
uv run python -m evaluation.run --seeds 1 --with-llm   # a quick try first
uv run python -m evaluation.run --with-llm             # writes evaluation/REPORT.md
```

One run does both modes: rules only, then with the LLM. It is 8 templates x 10 seeds (101 to
110) each time. With the LLM, both the local and the external side go to Splash, so nothing
leaves the Mac. Without `--with-llm` it runs rules only. Expect it to take a while: OCR and two
detector models run on every page.

Add `--price-in` and `--price-out` (rupees per million tokens) only if you want a cost line.

## 6. The held-out bill (Task 20)

The plan says the held-out bill is made by someone who has not seen PADPP's code. Do not let
any session with access to this repository make it. Either make it yourself, or ask a fresh
Claude chat with no files to make a synthetic electricity bill PDF and its answers, and save
them as:

```
samples/heldout/bill.pdf
samples/heldout/bill.truth.json
```

Then run step 5 again. The report gets a "Held-out bill" section only when both files exist.

## 7. Splash benchmark (Task 13, step 5)

`benchmarks/llm_fill.py` was never written. If time allows it will be on `duet/finish`;
otherwise the evaluation's `--with-llm` run is the measured evidence of how Splash fills gaps.

## 8. Final checks before you submit

```sh
uv run ruff check . && uv run ruff format --check .
git status                    # nothing from models/, data/ or .env
git log --oneline main..duet/finish
```

When you are happy, merge `duet/finish` into `main` yourself and push.
