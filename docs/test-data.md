# Where the test documents come from

Every document in this repo is made up. The brief disqualifies any submission that contains real personal data.

## How it works

I copy the **structure** of official blank forms and published rules, then fill them with invented people and numbers. A generator in `synthetic/` draws each document and saves the correct answers next to it, so accuracy can be measured.

`uv run python -m synthetic.generate` rebuilds the eight documents in `samples/` (the held-out bill in `samples/heldout/` is not made by it; see the end of this file). Every page of the PDFs carries a small footer saying it is made up. The spreadsheet has no pages, so the name of its sheet says so.

## Sources

| Document | Source | What I take from it |
|---|---|---|
| Sale deed, Tamil Nadu style | [Tamil Nadu Police Housing Corporation, blank model deed](http://tnphc.com/mel-sale-deed/SALE%20DEED-New%20Format%20(09.08.2017).pdf) | "VENDOR" and "PURCHASER", survey and sub-division numbers, "NORTH BY" boundaries. It names a real officer, whom I leave out. |
| Sale deed, Karnataka style | [Karnataka registration department, blank deed for a first sale](https://igr.karnataka.gov.in/storage/pdf-files/Sale%20Deed%20(First%20Sale).pdf) | Lettered schedules, occupation and age, Khata number (the property's number in the local tax records), acres and guntas |
| Sale deed, general | [West Bengal registration department, blank model deed](https://wbregistration.gov.in/(S(vobyd5iu4xkwjyhmalclsgl0))/Help/Model_Sale_Deed.doc) | Full party wording with PAN, amount in figures and words, "butted and bounded by", witnesses |
| BESCOM bill, layout | Real bills that a college published in a self-study report, 4 pages from 2022 and 2024. They belong to an organisation, and no private person is on them. The report's address names the college, so it is kept in the references README, outside the repo. The bills are for a high-voltage tariff, not a home. | The page: company name and "(Wholly Owned Government of Karnataka Undertaking)", the board's GSTN and the sub-division's office line, one row of labels over values (RR No., Account ID, Bill No., Billing Period, Bill Date, Due Date, Disconnection Date), "Name & Address:" with the name on its own line, "Meter Readings for Meter ID", the readings table with its seven rows, "Your Detailed Bill" with interest lines, a bill rounding adjustment and the total in words, and the "Details for NEFT/RTGS, This Bill Payment Only" box, whose account number ends with the customer's Account ID. I take no name, number, address, logo or signature. |
| BESCOM bill, lines and prices | [A redrawn bill with invented values](https://ebbillcalc.com/bescom-bill-explained/) (unofficial) | The lines and prices of a home bill, since the college is on a different tariff: RR No. (Revenue Register number, which identifies one electricity connection), Account ID, fixed and energy charges, P&G surcharge, fuel cost adjustment, tax, subsidy, net payable |
| Tamil Nadu bill (TNPDCL, drawn with its old name TANGEDCO) | [A redrawn bill with invented values](https://ebbillcalc.com/tnpdcl-bill-explained/) (unofficial). It links most of its explanations to the regulator's own documents. | The boxes, their order and their labels: Section, Circle, Distribution, Service Connection Number, Invoice No, Tariff applied, Billing cycle, final and initial readings, "Less: Govt subsidy", round off, security deposit. The slab prices and the worked example (380 units gives 1,881.00 energy, 1,035.00 subsidy, 846.00 to pay). I leave out its dark banner and watermark, its helpline row (a real phone number), and "Mobile No" and "Meter No", which it doesn't show. |
| Tamil Nadu slab prices | [Tariff table for Tamil Nadu](https://thediscombill.com/tariffs/tamil-nadu/) (unofficial), from TNERC Tariff Order 6 of 2025 | Price per unit for each range of units. The table gives monthly ranges, and I double them for a two-month bill. |
| Tamil Nadu consumer number | Articles only: [bill fields](https://www.tristarenergy.in/blog/understanding-tangedco-eb-bill), [consumer number](https://subspace.money/pay/tneb-bill-payment), [charges](https://powershutdown.in/tneb-bill-calculator/) (all unofficial) | Two-month cycle, 12-digit consumer number in 2-3-3-4 groups. The redrawn bill shows 2-3-3-3, but these articles and the 12-digit rule agree on 2-3-3-4, so I use that. |
| What any bill must show | [Maharashtra rules, 15.2.4](https://www.mahadiscom.in/consumer/wp-content/uploads/2017/11/SupplyCodeEnglishFinal20_01_2005.pdf) and [Punjab rules, Annexure 6](https://www.pspcl.in/pdfs/twenty-seventeen/07/SupplyCode20242507.pdf) | A check that the fake bills have the fields real ones are required to have |
| Tamil Nadu sheet stamp | [Tamil Nadu Registration Rules](https://indiacode.gov.in/server/api/core/bitstreams/8efd51e3-f67c-42f2-b42b-0b3065ff12e0/content), rule 86 | Each sheet of a deed that has more than one carries the document's number, the total number of sheets, its own number, and the registering officer's seal and signature |
| Public notice | [Karnataka notification of 29 August 2025 on the registration fee](https://igr.karnataka.gov.in/storage/pdf-files/RegistrationFee.pdf), English part only | The layout: "GOVERNMENT OF KARNATAKA", the number on the left, the secretariat's address and "dated:" on the right, an underlined "NOTIFICATION", numbered clauses, "By Order and in the name of the Governor of Karnataka," and the officer's post. I leave out the officer's name, the emblem, the gazette masthead and the Kannada text. The subject, clauses and number are my own. |
| Registration fee in Karnataka | [Karnataka registration department, Stamp Duty and Registration Fees](https://igr.karnataka.gov.in/110/Stamp%20Duty%20and%20Registration%20Fees/en), and the notification above | Stamp duty of 5% and registration fee of 2%. The fee is 2% by the notification of 29 August 2025, and the duty is 5% by the page. |
| Spreadsheet | None needed | Our own layout |
| Fonts | [Noto Sans and Noto Serif](https://github.com/notofonts/notofonts.github.io), regular and bold | Both have the ₹ sign. Free to use and share under the SIL Open Font License, kept in `synthetic/fonts/OFL.txt` |

All were read on 14 and 15 Dec 2026. The source files are not copied into this repo, except the fonts. They are kept in `PADPP-references/`, a folder beside the repo, with a README of where each came from. See "Real documents" below for why they are outside it.

**Where the BESCOM layout comes from.** From a college's real bills, which belong to an organisation, and from the redrawn home bill. I looked at them only to copy the layout, labels and standard wording. Every name, number and address on the bill is invented, and the board's own details (GSTIN, bank, IFSC) are lookalikes, not copies. The office code (`ZS` and two digits) is made up too, but it is too short to be mistaken for an ID, so it is not listed as a lookalike. Some lines come only from the redrawn home bill, because the college is on a high-voltage tariff and has demand charges instead of fixed charges.

**Where the Tamil Nadu layout comes from.** The guide's authors say they drew it from a bill that a reader gave them, with all personal details removed and every value invented. I have never seen or used that bill. I saw only the guide's own redrawing, and I copied layout and wording, not values. The Tamil Nadu subsidy is simplified: 200 free units, and 0.25 per unit on the next 200, for up to 500 units, and 100 free units above 500.

## Making sure a fake can't be a real person

| Detail | Rule |
|---|---|
| Aadhaar | Always fails the official checksum |
| PAN | Fourth letter is always D, which no real PAN uses. The brief's own example, `ABCDE1234F`, does the same. |
| GSTIN | Built around one of those PANs. On the BESCOM bill it carries state code 29 and is the board's, not a customer's, so it is a lookalike. |
| TANGEDCO consumer number | Starts with region 00, which isn't among the region codes I found, such as 02, 04 and 08 |
| BESCOM Account ID | Starts with 0000 |
| BESCOM bank transfer account | `ZB`, four digits, then the Account ID. The whole number names the customer, as it does on a real bill, so it is private (`CONSUMER_NO`), and so is the Account ID inside it. |
| BESCOM RR No., and all meter numbers | Start with ZZ, a prefix I haven't seen used |
| Survey number | Starts at 9000. Land owners can be looked up online by village and survey number, so a realistic low number could point to a real owner. I think no village goes this high, but found no official limit. |
| Deed document number | Starts at 90,000, for the same reason. Also my judgement, not an official limit. |
| Bank account in a deed | Starts with 0000, at a bank that doesn't exist (see IFSC) |
| Email | Ends in `example.com`, which is reserved for examples |
| IFSC | Bank code `ZZZZ`. In a deed it is the seller's bank, so it is private. On the BESCOM bill it names the board's own bank branch, which is the same for every customer of that office and cannot point to a person, so it is a lookalike. The bank there is called "Example Bank". |
| Phone | Uses the pattern 90000 000xx. India has no range reserved for examples, so this is the weakest rule. |
| Invoice No on the Tamil Nadu bill | `L` then 16 digits starting 00. It identifies one bill, not a person, so it is listed as a lookalike. |
| Names and addresses | Invented combinations. Towns, villages and PIN codes are real, because place names must look right to the detectors. |

**How the names were checked.** On 14 December 2026 I searched the web for every name of two or more words in `synthetic/people.py`, people and relatives alike. Each search was the bare name and nothing else. I replaced 15 that led to a public figure, such as a politician or an actor, or mostly to one known person, such as a college principal. Every replacement was searched for too.

This has limits. I looked only at the first page of results, and fame changes. Common Indian names will always match some private person, and that can't be avoided. What keeps the documents fake is that the name comes with an invented address and with ID numbers that can't be real.

`tests/test_synthetic.py` checks these rules on every template for seeds 1 to 10. It also searches each page for anything shaped like an ID that the answers leave out.

## Real documents

The brief says not to use real personal data "in this assignment". The owner has set this rule: put no real person's document or details in the repo, a test, a benchmark or a sample. A real document may be looked at only to copy its layout, and only if it belongs to an organisation or has had its personal details removed.

So I looked at three kinds: a college's own bills, a government notification and a rulebook. None belongs to a private person. I copy layout, labels and standard wording, never a name, number, address or signature. The notification names the officer who signed it, and I leave that out.

**The references stay outside the repo.** They sit in `PADPP-references/`, beside it. If a real file were inside the repo, a careless copy could put it in a test or a sample, and then every reader would have to be told that it is not what it seems. With the files outside, a search of the repo can show that none of their text is in it. The folder's README says where each file came from.

I still don't search for real bills. Many online samples have a real name, address or number that was never removed, and once I have seen one I can't be sure that none of it ends up in my work. A document is used only when its owner is an organisation, when its source says all personal details were removed, or when it is a blank form.

## What I won't use

- **Sample deeds and bills from Scribd, Studocu or property sites.** Several look like real signed documents.
- **Aadhaar and PAN image collections.** The ones I found appear to contain real cards.
- **[Maskara](https://huggingface.co/datasets/somukandula/maskara-indian-pii-200k)**, a made-up text set of Indian personal data, is a possible extra test for the detectors. It would be downloaded for a benchmark, not copied here. I haven't checked it yet.

## Known limits

- No electricity board publishes a blank sample bill that I could find. The BESCOM bill follows a college's real bills for layout, but those are for a high-voltage tariff, so the lines and prices come from a redrawing on an unofficial site. The Tamil Nadu bill follows a redrawing on an unofficial site. Real home bills will differ. The two-state requirement is met.
- What is based on a real document, and what is still guesswork:
  - Real: the BESCOM page layout, the Karnataka notification's layout, and what rule 86 says each deed sheet must carry.
  - Redrawn by others from real documents: the Tamil Nadu bill, and the BESCOM lines and prices.
  - Guesswork: the exact wording and look of the stamp on each sheet of a Tamil Nadu deed, the notice's subject and clauses, the bank, branch and office code on the BESCOM bill, and everything about the Karnataka deed's own stamp.
- The Tamil Nadu bill is drawn from one redrawing, by one site. Its slab prices come from a second unofficial site, and I doubled them myself to cover two months. The simplified subsidy is ours too. A slab is a range of units with its own price: the first units cost least, and each further range costs more.
- The Tamil Nadu bill prints "Fixed charges 0.00", and a dash for electricity tax. The source says homes have no fixed charge in the tariff order, and that it did not find the tax rate for homes. I follow it. It also shows no arrears line, so `arrears` is empty.
- The board is now called TNPDCL, and the bill is headed that way, with "(formerly TANGEDCO)". The answer sheet keeps `board_name` as `TANGEDCO` because the brief does.
- The tariff code `LA1A` comes from the source and is not checked against an official order. The Section, Circle and Distribution names are real places that fit the customer's town, but I did not check them against the board's list of offices.
- Both bills round the total to the nearest rupee, as the real ones do: 50 paise and above go up. The BESCOM line is "Bill Rounding Adjustment" and the Tamil Nadu one is "Round off (g)", so a total can differ from the sum of the other lines by up to 0.50.
- Real BESCOM bills can show interest on late payment and on tax. Ours print 0.00 on both lines, on every bill, so no answer holds them.
- The real BESCOM bills I saw write large amounts both with and without a thousands comma (some pages were badly scanned). Ours always use the Indian commas, such as 1,020.89.
- Stamp duty and registration fee are 5% and 2% in the Karnataka deed. Both are now confirmed: the 2% by the notification of 29 August 2025, and the 5% by the registration department's page (see Sources). In the Tamil Nadu deeds they are 7% and 2%. Those are typical figures, still not checked against the current rules.
- Rule 86 says what each sheet of a Tamil Nadu deed carries, but gives no template. Our stamp, in the bottom margin of every sheet, words it the way registered deeds usually do: "Document No. 92438 of 2026 of Book 1 contains 3 sheets", then "Sheet 1", then "Sub Registrar" and the office name. The seal and signature are drawn shapes and name nobody. The box on page 1 with the date, office, stamp duty and fee has no official template either. The Karnataka deed has one stamp box on page 1 only.
- Handwriting, regional language text, and real signatures and photographs are not covered.

Because I write both the documents and the rules, my scores will look better than real life. The remedy is a bill made separately by someone who has not seen the code. `samples/heldout/` holds one, added after the submission: a bill for a fictional "Sahyadri State Electricity Board" (Maharashtra), in a layout of its own, made by a separate AI agent (Gemini, in Antigravity) that worked in an empty folder outside this repository and never saw its code. Its values follow the fake-value rules above. `evaluation/run.py` scores it on a row of its own. No board file exists for it, so it tests a layout the rules were not written for. It is one bill, so what it shows is a first look and not a measure: the rules read 12 of its 17 fields, and 14 of 17 with the LLM (evaluation/REPORT.md, 16 Dec 2026). Its first score of 8 of 17 was a scoring mistake (the truth's amounts were read as floats), fixed after the submission. The eight other documents in `samples/` come from the generator the rules were written for.

`samples/unseen/` holds 20 more, for classification only: plain text written on 16 Dec 2026 by a separate agent (Claude Sonnet) that saw only the brief, never the code or the keyword lists. They are bills from six other boards, sale deeds in four state styles, a gift deed, a rental agreement, an encumbrance certificate, three public documents, water and gas bills, an email and a bank statement. `truth.json` says what each one is. The expected types were written down before they were run (`tests/classify/test_unseen_documents.py`). The boards and departments are real organisations; every person, number and address is invented, PANs start with ZZZZZ and Aadhaar numbers with 9999, and the commission members' names in the tariff order were replaced with their posts. Their people's names were not searched on the web the way the generator's were.
