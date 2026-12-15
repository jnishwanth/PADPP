# Held-out bill

`bill.pdf` and `bill.truth.json` were made after the submission by a separate AI agent (Gemini, in the Antigravity CLI), working in an empty folder outside this repository. It never saw this code. It was asked for one fake electricity bill in a layout of its own, in the style of a Maharashtra board, with values that follow the fake-value rules in `docs/test-data.md`. The board, "Sahyadri State Electricity Board", is fictional, and every value in it is made up.

No board file in `config/boards/` matches it, so it measures how the service copes with a layout its rules were not written for.
