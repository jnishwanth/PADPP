# Guide to this project

This guide is written for Nish. It explains what was built, why it was built that way, and what a panel might ask. It uses short sentences and explains each technical word the first time it appears.

There is one page per milestone. Each page says what the milestone does, why it is done that way, which files to open first, how to try it, and likely questions.

Read the pages in order. Later tasks add a line to the list below.

## Pages

1. [Fake documents, and what "done" means](01-fake-documents-and-done.md)
2. [Rules that rarely change: amounts, words, dates](02-rules-that-rarely-change.md)
3. [One bill, end to end](03-one-bill-end-to-end.md) (so far: storage, reading, bill rules, running the service)
4. [Finding personal data](04-finding-personal-data.md)
5. [The LLM gateway](05-the-llm-gateway.md) (the one place an LLM is asked, and why it blocks when unsure)
6. [Erasing, expiring and counting](05-erasure-expiry-and-metrics.md)
7. [Reading scans and photos](06-reading-scans.md)
8. [Spreadsheets](07-spreadsheets.md)

## Other places to look

- `docs/build-log.md`: a short entry per task. What was added, what was decided, what is still open.
- `docs/requirements.md`: the list of things the service must do. This is the definition of "done".
- `AGENTS.md`: the working rules for this repo.
