# Page 2: Rules that rarely change

This page covers the second milestone: the small parts of the service that read plain values and never need a model. Task 4 builds the first half: amounts, amounts in words, dates and the language files. Task 5 will add ID numbers (PAN, Aadhaar and the like) to this same page.

## What it does

Bills and deeds print the same fact in many ways. These helpers turn each way into one clean value that a computer can compare.

| Printed | Read as | Function |
|---|---|---|
| `₹12,34,567.00`, `Rs. 45,75,000/-`, `Rs.1,905.60` | a `Decimal` such as `1234567.00` | `parse_amount` |
| `Rupees Twenty Three Lakh Two Thousand Only` | the whole number `2302000` | `words_to_number` |
| `24th day of March 2026`, `01/10/2026`, `14 Oct 2026` | a date | `parse_date` |
| `௧௨௩` or `१२३` | the text `123` | `to_ascii_digits` |

If the text is not exactly what a function expects, it returns `None`. It never guesses. A later task treats `None` as "rule found nothing" and, only if needed, asks for a second opinion.

## Why it is done this way

- **Indian grouping.** Indians write 12,34,567, not 1,234,567. The first comma comes after three digits, then every two. The amount reader accepts both styles, and rejects things such as `1,5` that could mean a decimal comma.
- **`Decimal`, not `float`.** A float is a number the computer stores in binary, and it cannot hold 0.1 exactly. Money must be exact, so we use Python's `Decimal`, which keeps the digits as written.
- **Day first.** In India `01/10/2026` is 1 October. We never read it month first. A date such as `01/13/2026` is therefore rejected, not guessed.
- **Two-digit years.** `05/04/26` is 2026. Years 69 to 99 count as 1900s, which is the rule Python itself uses.
- **Scales.** The Indian words go lakh (100,000) and crore (10,000,000). The code adds up the groups: "Twelve Lakh Thirty-Four Thousand ..." is 12 times 100,000, plus 34 times 1,000, and so on. It rejects nonsense such as "Two Lakh Three Lakh" or "Twelve Five".
- **Joined words.** OCR is software that reads text out of a picture, and it sometimes drops the space, giving "FortyFive". The reader splits such a word using only the words in the language file, picking the split with the fewest pieces.
- **Any script's digits.** Python knows which characters are decimal digits in every script (`unicodedata`). We ask it, rather than keeping our own table, so Tamil, Hindi, Bengali and Arabic digits all work.

## Language files

Every word that belongs to a language lives in `config/languages/<code>.yaml`, never in code. That covers number words, month names, the little words around a date ("day of", "th"), the filler words in an amount ("Rupees", "Only", "and"), and later the labels on bills and deeds. To add Tamil you write `ta.yaml`. No Python changes.

`get_language("en")` reads the file once and remembers it. An unknown code raises `KeyError` carrying only the code. A broken file raises `ValueError` naming only the language, because the reader's own message can quote the file.

## Files to open first

1. `config/languages/en.yaml`: all the words.
2. `src/padpp/languages.py`: how the file is loaded.
3. `src/padpp/values/numbers.py`, `words.py`, `dates.py`: one job each.
4. `tests/values/`: the examples, including the formats the fake documents print.

## How to try it

```
uv run pytest tests/values tests/test_languages.py -v
uv run python -c "
from padpp.values.words import words_to_number
from padpp.values.numbers import parse_amount
print(words_to_number('Rupees Twenty Three Lakh Two Thousand Only'), parse_amount('Rs. 1,61,140/-'))"
```

## What the panel might ask

- **Why not a library for dates?** Libraries guess the order of day and month, and different ones guess differently. Ours is about forty lines and cannot read `01/10/2026` as January.
- **Why does "Land belonging to" give `None` and not 0?** Any unknown word makes the whole text not a number. A wrong amount is worse than none.
- **Why is "and" a filler word and not a number?** It has no value. It only joins parts ("Five Hundred and Sixty").
- **What about Tamil or Hindi words?** The code is ready: add a language file. We have only English words for now, and this milestone says so plainly. Digits in other scripts already work.
- **How does this meet the "same amount" requirement (EDGE-4)?** `₹12,34,567.00` and the words for it both come out as 1234567. A test in `tests/values/test_words.py` checks it. Task 16 checks it through the service.
