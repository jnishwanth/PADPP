# 7. Spreadsheets (Task 17)

## What it does

A CSV, Excel or JSON file is read as a table, without any LLM. The reply lists each column (its name, its type and, if it is personal, its kind), the row count and the rows. A personal column's cells are empty in the reply. Every other cell is searched for personal data, like the text of a bill.

## Why it is done this way

- **No LLM.** A table can be read exactly, so there is nothing for a model to guess. The only text we ever clean is for a model, and none is sent.
- **Three ways to find a personal column.** (1) Its heading has a word from `column_headings` in `config/languages/en.yaml` ("Mobile", "Aadhaar"). (2) At least half of its cells are, whole, the shape of an ID (a PAN under the heading "ref2"). (3) The finder found a name, an address or an ID in at least half of its cells, in all but one of their letters (a column of names under "ref1"). A note that only mentions someone is not a personal column: its cells are cleaned one by one.
- **Exact digits.** Excel often stores a 12-digit Aadhaar as a number, which a float would round. We turn a float back into the digits it was written with.
- **10,000 rows at most.** More are dropped and the reply says `rows_limited`.
- **Level.** A table is INTERNAL, CONFIDENTIAL if anything personal is in it, and RESTRICTED if it holds an Aadhaar or a PAN.

## Files to open first

1. `src/padpp/readers/tables.py`: `read_table`.
2. `src/padpp/doctypes/structured/handler.py`: `describe_columns` and the rules.
3. `src/padpp/privacy/tables.py`: finding a column by what the finder found, and cleaning each cell.
4. `src/padpp/pipeline.py`: where the two calls to `privacy/tables.py` sit.

## How to try it

```
uv run pytest tests/readers/test_tables.py tests/doctypes/test_structured.py tests/privacy/test_tables.py -v
```

## What the panel might ask

- **What if the heading is "ref1" and the column holds names?** The finder finds the names; a column that is mostly found is hidden whole. That needs the name models.
- **Why not hide every cell the finder found, and nothing else?** One missed name would then show. A whole column is hidden when the heading or most of the values say so.
- **What about a second sheet?** Only the first sheet is read, and only it is shown.
- **What is left open?** A file with no delimiter is read as a one-column CSV only if every line is short (200 characters) and holds no comma, semicolon, tab or bar. Names in a notes column need the models.

## When a model reads two cells as one ID (16 Dec 2026)

On the Mac, with the real models, the Units column of the customer sheet showed Aadhaar masks ("XXXX-XXXX-XXXX") in some rows. The column itself was judged correctly. The cause was Chitragupta: it reads the table as one text and took "1027", a tab, and "2450.00" (Units, then Amount Due) to be one Aadhaar, or one phone number. Every cell such a finding touches is masked.

Now, in `src/padpp/privacy/tables.py`, a model's ID (Aadhaar, PAN, phone, IFSC, email, GSTIN) that runs over the edge of a cell is cut at the edges. Each piece stays hidden only if it has that ID's shape on its own, checked by the same rules as the ID layer (`values/ids.py`). A real Aadhaar in its own cell is still hidden, even when the model's finding spills into the next cell. A name or an address that crosses cells is still hidden whole, and so is anything the ID rules or the context words found.

Open first: `_by_cell` in `src/padpp/privacy/tables.py`, and the last four tests in `tests/privacy/test_tables.py`.

**What the panel might ask: could this let a real ID through?** Only if an ID were split across two cells, and neither piece had an ID's shape. A spreadsheet keeps one value per cell, and an ID column is also judged by its values (`values/ids.py`), which hides the whole column.
