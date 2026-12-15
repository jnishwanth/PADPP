# Page 2: Rules that rarely change

This page covers the second milestone: the small parts of the service that read plain values and never need a model. Task 4 builds the first half: amounts, amounts in words, dates and the language files. Task 5 adds the second half: finding ID numbers (Aadhaar, PAN and the like). It is the last section of this page.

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

- **Indian grouping.** Indians write 12,34,567, not 1,234,567. Counting from the right, the first comma comes after three digits, then every two. The amount reader accepts that style, the Western style (1,234,567) and no commas at all. It rejects every other comma, such as `1,5`, `1234,56` or `1,23`. Some countries write a decimal comma, so `1234,56` could be 1234.56, and reading it as 123456 would be a silent mistake. `None` is safer.
- **`Decimal`, not `float`.** A float is a number the computer stores in binary, and it cannot hold 0.1 exactly. Money must be exact, so we use Python's `Decimal`, which keeps the digits as written.
- **Day first.** In India `01/10/2026` is 1 October. We never read it month first. A date such as `01/13/2026` is therefore rejected, not guessed.
- **Two-digit years.** `05/04/26` is 2026. Years 69 to 99 count as 1900s, which is the rule Python itself uses.
- **Scales.** The Indian words go lakh (100,000) and crore (10,000,000). The code adds up the groups: "Twelve Lakh Thirty-Four Thousand ..." is 12 times 100,000, plus 34 times 1,000, and so on. It rejects nonsense such as "Two Lakh Three Lakh" or "Twelve Five".
- **Joined words.** OCR is software that reads text out of a picture, and it sometimes drops the space, giving "FortyFive". The reader splits such a word using only the words in the language file, picking the split with the fewest pieces.
- **Any script's digits.** Python knows which characters are decimal digits in every script (`unicodedata`). We ask it, rather than keeping our own table, so Tamil, Hindi, Bengali and Arabic digits all work.

## Language files

Every word that belongs to a language lives in `config/languages/<code>.yaml`, never in code. That covers number words, month names, the little words around a date ("day of", "th"), the filler words in an amount ("Rupees", "Only", "and"), and later the labels on bills and deeds. To add Tamil you write `ta.yaml`. No Python changes. The words that sit beside an ID ("Aadhaar", "PIN") are in the same file, under `id_words`.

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

## ID numbers

`src/padpp/values/ids.py` finds Indian ID numbers in text. It is the first and cheapest layer of personal-data detection. Later, a library called Presidio runs it as one of several detectors, and the last check before any text goes to an outside LLM uses a looser version of the same shapes.

### What it finds

| Kind | Shape | Example (made up) |
|---|---|---|
| Aadhaar | 12 digits, first digit 2 to 9, in groups of 4 | `4821 7736 1094` |
| PAN | 5 letters, 4 digits, 1 letter | `ABCDE1234F` |
| GSTIN | 2 digits, a PAN, then 3 more characters, the middle one `Z` | `33ABCDE1234F1Z5` |
| IFSC | 4 letters, `0`, 6 letters or digits | `ZZZZ0001234` |
| Phone | 10 digits, first 6 to 9, optional `+91`, `91` or `0` | `+91 90000 00012` |
| Email | something, `@`, a domain | `name@example.com` |
| PIN code | 6 digits, first 1 to 9, but only with a clue (below) | `Salem - 636455` |

`find_ids(text)` returns a list of `Finding(kind, start, end, layer, score)`. `start` and `end` are positions in the text you gave it, so the caller can cut the value out or replace it. `score` is how sure the rule is, between 0 and 1.

### The Verhoeff checksum

A checksum is a spare digit at the end of a number, worked out from the other digits. Anyone can recompute it. If the spare digit does not match, the number was mistyped or misread. Aadhaar's last digit is a Verhoeff checksum. Verhoeff's method uses two small tables and was designed so that it catches every single wrong digit and nearly every pair of swapped neighbours. Read the digits from the right, look up each one in the tables, and the running result must end at 0.

Why a misread digit fails it: change one digit and the running result lands on something other than 0. That is the whole idea. OCR (software that reads text out of a picture) often turns an `8` into a `B` or a `0` into an `O`, and the checksum shows it.

Why we still hide a number that fails it: **the checksum only changes the score, never the decision.** If OCR misread one digit, the number on the page is still one person's Aadhaar. Our copy of it is wrong, but the page it came from is not. If we dropped every number that fails, one blurred digit would let an Aadhaar through to an outside LLM. Hiding a harmless 12-digit number costs little. Leaking an Aadhaar costs a lot. An Aadhaar that passes scores 0.95, one that fails scores 0.6.

### Letters that look like digits

OCR confuses `O` with `0`, `I` and `l` with `1`, `B` with `8` and `S` with `5`. We read those letters as digits only when the word "Aadhaar" (or another word from `id_words` in the language file) is within 20 characters before the number. Without the label, `4821 77B6 1O94` is probably not an Aadhaar and is left alone. With it, we trust the context.

### Uneven spacing, lower case and decimals

- **OCR spaces the groups of an Aadhaar unevenly**: `4821 77361094`, `4821 7736\n1094`, `4821/7736/1094`, a double space. Between any two digits the rule accepts up to three of: space, line break, hyphen, slash. A tab is not allowed, because a tab separates two cells of a spreadsheet. If the groups are 4-4-4 (or all 12 digits together) no label is needed. Any other grouping needs the word "Aadhaar" nearby, so that dates, bill numbers and phones are not caught.
- **Lower case.** `abcde1234f` is still a PAN. The same goes for a GSTIN and an IFSC. Without a label such as "PAN" just before it, the score drops to 0.5. The patterns list `a-z` and `A-Z` by hand, because a case-blind pattern would also take the Kelvin sign for a K.
- **Decimals.** `Rs 9876543210.50` is an amount. A value followed by a point and a digit, or preceded by a digit and a point, is not an ID.

### What is not an ID

- **A value inside a longer run of letters or digits.** `L0074471178961193` is an invoice number. It holds 10 digits that look like a phone and 12 that look like an Aadhaar, but a real ID is not glued to other characters. A value is only an ID if the character before and after it is not a letter, digit or underscore.
- **A number joined to more digits by a space or hyphen.** `4111 1111 1111 1111` is a card number, and its first 12 digits look like an Aadhaar. A group of digits joined to another group is a longer number, so it is skipped. When the word "Aadhaar" is right before, we hide it anyway.
- **An Aadhaar starting 0 or 1.** Real ones never do. A number such as `004540062222` is left for the consumer-number rule.

### PIN codes are the hard one

Six-digit numbers are everywhere: meter readings, amounts, bill numbers. So a PIN code counts only with a clue:

1. **A PIN word before it**, such as `PIN 636455` or `Pincode: 636455` (score 0.9).
2. **A place name and a dash**, such as `Salem - 636455`. The dash may sit at the end of a line, because PDFs break lines there (score 0.7).
3. **A state name before it**, with no dash, as in `Chennai, Tamil Nadu 600001` (score 0.8). The state names are in the language file under `states`.
4. **The end of an address**: a word, a comma, then the number, then the end of the line or a full stop, as in `Annur, Coimbatore, 641653.` (score 0.5).

A bare `Reading 636455` is not reported. This is the one place where we accept a miss, because hiding every six-digit number would make the output useless. A PIN code alone also points to a town, not a person.

### The fourth letter of a PAN

A real PAN's fourth letter says who holds it (`P` for a person, `C` for a company). Our fake PANs use `D`, which no real PAN uses, so they can never be someone's real number. The rule must still find them. The fourth letter only changes the score, never the finding. That way a real PAN with another unusual letter is never missed.

### Digits in other scripts

The text is first turned into plain 0-9 digits with `to_ascii_digits`, character for character, so every position still points into the original text. An Aadhaar written with Tamil or Devanagari digits is found too.

### What a finding does not tell you

- Two kinds may overlap. `919000000012` is both a phone (`91` then 10 digits) and an Aadhaar shape, and we report both. Whoever uses the findings must handle overlaps.
- The board's own GSTIN and bank code on a bill are shaped like IDs, so they are found. They are not personal. Hiding them is harmless.

### Files to open first

1. `src/padpp/values/ids.py`: the patterns, then `find_ids`.
2. `src/padpp/models.py`: `Finding`, `Kind` and the other shared types.
3. `tests/values/test_ids.py`: the cases, and the check against every fake document in `samples/`.

### How to try it

```
uv run pytest tests/values/test_ids.py -v
uv run python -c "
from padpp.values.ids import find_ids
text = 'Aadhaar 4821 7736 1094, PAN ABCDE1234F, Salem - 636455, Reading 636455'
for f in find_ids(text): print(f.kind.value, repr(text[f.start:f.end]), f.score)"
```

### What the panel might ask

- **Why not use Presidio's own Aadhaar detector?** In our test it found every valid number but none with a wrong checksum or one misread digit. It hides only what passes. We replace it with ours.
- **Why hide a number that fails the checksum?** See above: one misread digit would otherwise let a real Aadhaar through.
- **Why do you accept missing a bare six-digit PIN code?** Because it appears next to everything. We rely on the context rules, and a later layer (a name and address detector) catches the full address anyway.
- **Does the finding hold the value?** No. It holds positions only, so a log of findings cannot leak a number.
- **Is the PAN fourth-letter rule a weakness?** No. We deliberately do not use it to reject anything.
