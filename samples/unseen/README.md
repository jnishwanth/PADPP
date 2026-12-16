# Unseen documents

Fifteen fake documents, added on 16 December 2026, after the submission. They were made to answer one question a reviewer asks: the brief names categories, not layouts, so how does the service do on a document in one of those categories that its rules were not written for?

They were written by an AI review session (Claude) that had read the brief and the README but not `src/` or `config/` when it chose them, so the layouts were not picked to suit or to defeat the rules. Every name, ID and number is made up; the Aadhaar numbers pass the Verhoeff check but belong to no one.

| File | Category in the brief | What is new about it |
|---|---|---|
| `bill_msedcl.pdf` | EB bill | MSEDCL, a board with no file in `config/boards/`; the meter readings in a table of headings over values |
| `bill_tsspdcl.pdf` | EB bill | TSSPDCL; free text with several `Label: value` pairs on one line; two-digit years |
| `bill_kseb.pdf` | EB bill | KSEB; two label and value pairs to a table row; dotted dates |
| `water_bill.pdf` | Utility invoice | A water board's bill. No type fits it, so it should be UNKNOWN and still confidential |
| `rental_agreement.pdf` | Unstructured, confidential | No type fits it: UNKNOWN, restricted |
| `gift_deed.pdf` | Unstructured, confidential | A transfer that is not a sale: UNKNOWN, restricted |
| `encumbrance_cert.pdf` | Unstructured, confidential | A table of past transactions on a property: UNKNOWN, restricted |
| `sale_deed_vendor.pdf` | Sale deed | "Vendor" and "Purchaser", "son of", "North by:"; the price in words (44 lakhs) disagrees with the figures (45 lakhs) |
| `tariff_order.pdf` | Public | A regulator's tariff order, with no "Subject:" line |
| `guideline_value.html`, `guideline_value_print.pdf` | Public | A guideline value notification, as a web page and as a PDF |
| `notice_with_pii.pdf` | Public | A public notice that names a person, with an Aadhaar number and a phone |
| `property_register.csv` | Structured | A property register with short headings (`Rel`, `UID`, `Ph`) |
| `transactions.json` | Structured | Records nested inside records |
| `tariff_table.xlsx` | Structured | A public tariff table with nothing personal in it |

Each `<stem>.truth.json` is in the format of `samples/*.truth.json`, with one more key, `sensitivity`: the level the document should get at the least. `fields: null` means its fields are not scored, only its type, its level and leaks: there is no type with fields for it, or (for the nested JSON) no agreed shape. Where a field could be read two ways, the truth takes the reading the other samples use: a duty and a tax are added into `taxes`, a charge that is neither fixed, energy nor tax goes into `other_charges`, a title such as "SHRI" is not part of a name, and the rounded total is the total.

`evaluation/run.py` scores them on rows of their own, apart from the synthetic templates. No board file or keyword was added for them: they measure what the service does with a document it has not been prepared for.

`make_unseen.py FOLDER` writes them again, with their truths.
