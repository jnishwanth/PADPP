# Working in this repo

A service that turns Indian bills, deeds, spreadsheets and notices into clean JSON. No personal data may reach an outside LLM, and we must be able to prove it. Built for a take-home assignment, due Thursday 17 Dec 2026, afternoon.

Read before changing anything:

- `docs/requirements.md`: what "done" means. Every line has a test or a document behind it.
- `docs/superpowers/specs/2026-12-14-document-parser-design.md`: the design, with a word list in section 2
- `docs/superpowers/plans/2026-12-14-document-parser.md`: the tasks and exact interfaces
- `docs/test-data.md`: where the fake documents come from

## Commands

```
uv run padpp                          start the API and worker on port 8080
uv run pytest                         all tests
uv run pytest --requirements          all tests, then each requirement and its status
uv run python -m synthetic.generate   rebuild the fake documents
uv run --group benchmarks python -m benchmarks.<name>
uv run python scripts/prove_fix.py --change <commit> --tests <test ids>
```

## Never

1. Put a real person's document or details in this repo, a test, a benchmark or a sample. Real documents may be looked at only to copy their layout, and only if they belong to an organisation or have the personal details removed. Use the sources in `docs/test-data.md`.
2. Put a personal value, file name or exception message in a log, warning, error reply or temp file.
3. Import a network library in `src/padpp/` outside `src/padpp/gateway/`. The one exception is `src/padpp/setup_models.py`.
4. Give the gateway raw text. It accepts only `CleanText`, and only `privacy/` makes that.
5. Import `privacy`, `gateway`, `storage` or `api` from `src/padpp/doctypes/`.
6. Commit a secret or the `.env` file.

When unsure whether something is safe to send, block it.

## Tests come first

1. Write the test. Run it. See it fail for the reason you expect, not from a typo or a missing import.
2. Write the least code that makes it pass.
3. Run the whole suite.

Never delete or loosen a test without saying so in the build log, with the reason.

**Requirement tests** in `tests/acceptance/` are our definition of done. They use the service only from outside, through the API and settings.

- A test for something not built yet is marked `@pending("Task N")`. It is expected to fail, and the suite breaks if it starts passing with the mark still on.
- The task that builds the feature removes the mark.
- Never weaken an assertion to get a pass. If a requirement test is itself wrong, fix it in its own commit and say why in `docs/build-log.md`.

## Prove every fix

A test turning green doesn't show which change fixed it. So:

1. One fix per commit, with its test.
2. Run `scripts/prove_fix.py`. In a separate copy of the repo, it undoes only that change and expects the test to fail again.
3. If the test still passes without the change, that change is not the fix. Find what is, or improve the test.
4. Record the result in `docs/build-log.md`.

Privacy checks overlap on purpose, so one can hide that another is broken. Each needs its own test that fails when only that check is removed.

## Choosing tools

PDF reader, OCR, detectors and LLM each sit behind a small interface. Write the rule for picking a winner into the benchmark file before running it. Losers stay in `benchmarks/candidates/`.

## Writing code

- Small files with one job. No options or layers that nothing uses yet.
- Comments explain why, not what.
- Text is Unicode. Labels, number words and month names belong in `config/languages/`, never in code.
- One commit per task or fix, with messages like `feat:`, `fix:`, `test:` or `docs:`.

## Writing for the owner

Nish is new to OCR, name detection and encryption, will read this later, and must be able to explain every line to the panel. With each task, update:

- `docs/guide/`: one plain-language page per milestone. What it does, why it's done this way, which files to open first, how to try it, and what the panel might ask.
- `docs/build-log.md`: a short entry per task. What was added, tests added, decisions made, fixes proved, anything left open.

Use short sentences and explain any technical word the first time it appears. Report failures and weak numbers as they are.
