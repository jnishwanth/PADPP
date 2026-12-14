# Build log

One short entry per task: what was added, tests added, decisions made, fixes proved, and anything left open.

## Task 1: Project setup and the fix checker

**Added**
- The uv project: `pyproject.toml` (Python 3.13 only, `src/` layout, `dev` group with pytest and ruff, an empty `benchmarks` group), `.python-version`, `.gitignore`, `uv.lock`, and an empty `src/padpp/` package.
- `scripts/prove_fix.py`: undoes one commit in a separate git worktree and expects the test to fail again. Exit code 0 means proved, 1 not proved, 2 can't tell.
- The first guide pages: `docs/guide/README.md` and `docs/guide/01-fake-documents-and-done.md`.

**Tests added**: `tests/test_prove_fix.py`, 10 tests. They cover a real fix, a bystander commit, two changes that each hide the bug, a test that fails before the undo, a conflicting undo, an unknown commit, tests that cannot run after the undo, the working folder being left alone, the temporary copy being removed, `tests/` being put back after the undo, and a run of the real script from the command line.

**Decisions**
- Pytest runs with strict markers and with warnings treated as errors.
- Only exit codes 0 and 1 from pytest count as an answer after the undo. Anything else (such as an import error) is "can't tell", not proof.
- The checker's test repos set their own git name and email, turn off commit signing, and ignore the machine's git config.
- The project is built with `uv_build`, uv's own build tool. It understands the `src/` layout with no extra settings, and it is the one uv recommends, so there is nothing else to install.
- `pythonpath = ["scripts"]` in the pytest settings. `scripts/` is a plain folder, not a package, so without this the tests could not do `import prove_fix`.
- Ruff (the linter and formatter) skips the `docs` folder and `.superpowers`. Ruff also reformats the Python examples written inside markdown files, and on the first run it silently rewrote the plan. Documents are not code, so they are left alone.
- `[project.scripts]` is left out until the task that creates the command-line tool.

**Fixes proved**: none yet. This task builds the checker itself.

**Open**: nothing.

## Task 2: Fake document generator

**Added**
- `synthetic/`: makes eight kinds of fake document with their correct answers. `make(template, seed)` gives one. `uv run python -m synthetic.generate` rebuilds `samples/` with seed 1.
- `samples/`: 8 documents and 8 `.truth.json` files, 2.8 MB in all. The 5-page scan is most of that.
- `synthetic/fonts/`: Noto Sans and Noto Serif, regular and bold, with their licence. 1.8 MB.
- A `synthetic` dependency group, installed by a plain `uv run`. The service must not rely on it.

**Tests added**: `tests/test_synthetic.py`, 317 tests, about 6 seconds. Most repeat one check over templates and seeds 1 to 10. They cover: fake IDs follow the rules, nothing personal is printed but left out of the answers, every answer is printed beside the right label, bills add up, dates and ages make sense, nothing overlaps or runs off a page, scans hold no text, and the saved samples are up to date.

**Decisions**
- Two files the plan doesn't list. `synthetic/common.py` holds the answer sheet, amounts, fonts and footer that bills, deeds and notices share. `synthetic/deed_wording.py` holds the long fixed paragraphs of the deeds.
- Every PDF page has a small footer saying it is made up, so a sample can't be passed off as a real bill or deed. In the spreadsheet, the sheet's name says so.
- Noto fonts, because Liberation Fonts, our first choice, turned out to have no ₹ sign. Serif for deeds and sans for bills, so OCR is tested on both.
- Pillow and numpy damage the scans. OpenCV was not needed.
- Scans use different people from the digital version of the same layout.
- The TANGEDCO bill prints names in capitals and shows the arrears line only when something is owed. Then `arrears` is empty rather than zero.
- Survey numbers, document numbers, RR numbers (BESCOM's number for one electricity connection), meter numbers and bank accounts got their own "can't be real" rules. They are in `docs/test-data.md`.
- The sale price in words, the two part payments, the stamp duty and the registration fee all count as private, because the price can be worked out from them. Stamp duty and fee were left out at first. The review caught that.

**Checked by breaking it**: seven faults were put in one at a time: number overflow in the damage, swapped readings, neighbours left out of the answers, no checksum rule, a column too narrow, words that differ from the price, and a "scan" that keeps its text. Each made at least one test fail. The plan's own damage test did not notice the overflow. `test_ink_stays_darker_than_paper` did.

**Fixes proved**: none in the first version. Faults found while building were fixed before the first commit, so there is no earlier commit to undo. Later ones are under "After the review" below.

**Open**
- Two five-digit meter readings side by side, such as `83827 84225`, look like a phone number. The detectors will need to cope with that.
- The TANGEDCO layout, its slab prices (a price for each range of units, rising with use), and the registration stamps on both deeds are guesses. See "Known limits" in `docs/test-data.md`.
- `synthetic/deeds.py` is still long, at 540 lines, after its fixed wording moved out. The next step would be one file per state.

### After the review

A reviewer found the documents and answers correct, but showed that many wrong answers would have gone unnoticed.

**Tests added**: 79 more, 396 in this file now, about 6 seconds.
- Each seller and buyer is matched, in order, with the sentence that describes them.
- More answers must sit beside their label: witnesses, price, village, taluk, district, area and the end of the billing period.
- Deeds must list the price, stamp duty, fee, survey and plot number, area and village as private.
- The saved samples are compared by their text and cells, not only by their answers.

**Checked by breaking it**: 24 wrong answers were put in one at a time, such as sellers in the wrong order or a bank account left out. Each made at least one test fail. Before these tests, 21 of the 22 we tried went unnoticed.

We also left out every private value in turn, on all seven PDF templates and ten seeds. That showed a fault in our own search for unlisted values. It blanked out ages, and an age such as 62 also vanished from the middle of an Aadhaar number, which then no longer looked like one. It also didn't know the shape of consumer and meter numbers. Both are fixed, and every value left out is now noticed.

**Names replaced**: 15 that matched a public figure, or mostly one known person. `docs/test-data.md` says how the names were checked, and the limits. No test can prove this.

**Fixes proved**: each commit was undone on its own with `scripts/prove_fix.py`, and its test failed again.

| Commit | Fix | Test that fails without it | Result |
|---|---|---|---|
| `f085bbd` | Stamp duty and fee are listed as private | `test_deeds_list_what_was_sold_and_for_how_much` | Proved |
| `879da42` | The spreadsheet's sheet name says it is made up | `test_every_document_says_it_is_made_up` | Proved |
| `544b376` | Scans are compressed once, not twice | `test_scans_are_compressed_only_once` | Proved |
| `ab10546` | The two scans are damaged differently | `test_each_scan_gets_its_own_damage` | Proved |
| `4b6b171` | Each private value is listed once | `test_no_private_value_is_listed_twice` | Proved |

Run from the latest commit, the first three now say "can't tell". Later commits changed the same files, so the undo no longer fits. To repeat one, run the script from a separate copy of the repo at that commit, with `--change HEAD`.

**Worth knowing**
- Compressing twice did little harm: between 1% and 2% of the dots changed.
- Page 1 of both scans still leans the same way. The plan sets the tilt at 1.2 degrees, so only the direction can vary, and here it came out the same. The stamp and specks differ.
- Moving the deed wording to its own file changed no sample by a single byte.

## Task 2b: Redraw the Tamil Nadu bill from a proper source

The first Tamil Nadu bill was mostly guesswork. A guide on ebbillcalc.com redraws a TNPDCL bill with invented values and links most explanations to the regulator's documents. We now follow its layout. (TNPDCL is the new name of TANGEDCO.)

**Added**
- `bill_tangedco` and `bill_tangedco_scan` are redrawn in `synthetic/bills.py`: a header, then boxes for the invoice, the consumer, the connection, the bill, energy consumption, charges, security deposit and notes. We left out the source's banner and watermark, the helpline row (a real phone number), "Mobile No", "Meter No" and the slab table.
- Slab prices from TNERC Tariff Order 6 of 2025, doubled to cover two months. A simplified subsidy: 200 free units plus 0.25 on the next 200, up to 500 units, and only 100 free above that. Worked check: 380 units gives energy 1,881.00, subsidy 1,035.00, net 846.00.
- The total is rounded to a whole rupee on a "Round off (g)" line, which can be negative. So `total_amount` can differ from the sum of the other lines by up to 0.50.
- `TN_OFFICES` in `synthetic/people.py`: Section, Circle and Distribution names for each of our five towns.
- A second commit replaced `K. S. Balakrishnan` with `P. S. Venkatachalam` (father `P. Sundaram`).

**Tests added or changed** (`tests/test_synthetic.py`, 538 tests now)
- The labels for the Tamil Nadu bill follow its new layout. The subsidy test knows it is printed positive and stored negative.
- Bills now add up as parts plus the round-off line the page prints, so a wrong round-off is caught. Both signs of round-off must turn up in seeds 1 to 10.
- Charges are checked against a second copy of the tariff written in the test, for seeds 1 to 40, with a bill over 500 units that gets 100 free units.
- Also: the worked example, the dates (period starts June to September, invoice 1 to 3 days after it ends, due date at least 5 days later), readings final-first with commas, box order, the things left out, no helpline number, the security deposit adding up, and the office names.
- `other_charges` is now checked against the surcharge lines only for BESCOM, where it is a sum. The Tamil Nadu bill prints it directly, and the label test checks it. "No helpline number" passes on the old drawing too, because the old drawing had none. It is a guard.

**Decisions**
- Is a Section, Circle or Distribution name personal? The rule was "would this narrow down where the customer lives?". A section office serves one town, so `OMALUR` is listed as a `PLACE`, like the village in a deed. A circle and a distribution cover a whole district, as a district does in a deed, which we don't list. This is a judgement. If the detectors turn out to need the district, add it.
- The source draws the service connection number in 2-3-3-3 groups. We keep 2-3-3-4 because the other sources and the 12-digit rule agree.
- `fixed_charges` is `0.00` (printed so), `taxes` is `None` (printed as a dash), `arrears` is `None` (no such line). `other_charges` is `0.00`.
- Some bills are small enough that the free units cover everything, so the total is 0.00. About one draw in seven is like that. It is a real case, and worth having.
- `"Rs. 846/-"` and the tax code `996912` are listed as lookalikes. The first looks like how deeds write an amount, and the second has six digits like a PIN code. Neither is personal.
- Bill layouts are drawn in boxes of equal height per row, as the source does.

**Fixes proved**

| Commit | Fix | Tests that fail without it | Result |
|---|---|---|---|
| `51e24af` | Tamil Nadu bill drawn the way the board lays it out | slabs and subsidy, dates, labels, printed sums, positive subsidy, box order, round-off signs, samples up to date | Proved |
| `c57dd7e` | Replace a name shared with a musician | None. No test can say whether a name matches a public figure. | Not provable |

**Open**
- The Section, Circle and Distribution names are not checked against the board's list of offices.
- The scan's stamp circle can land on the notes at the bottom of the Tamil Nadu scan. That is part of the damage, not a fault in the bill.
- `docs/superpowers/plans/2026-12-14-document-parser.md` still names `K. S. Balakrishnan` as an example of an initials-style name. The plan was not edited.
- `synthetic/bills.py` is now about 500 lines. Each board could have its own file.
