# Where the test documents come from

Every document in this repo is made up. The brief disqualifies any submission that contains real personal data.

## How it works

We copy the **structure** of official blank forms and published rules, then fill them with invented people and numbers. A generator in `synthetic/` draws each document and saves the correct answers next to it, so accuracy can be measured.

`uv run python -m synthetic.generate` rebuilds the eight documents in `samples/`. Every page of the PDFs carries a small footer saying it is made up. The spreadsheet has no pages, so the name of its sheet says so.

## Sources

| Document | Source | What we take from it |
|---|---|---|
| Sale deed, Tamil Nadu style | [Tamil Nadu Police Housing Corporation, blank model deed](http://tnphc.com/mel-sale-deed/SALE%20DEED-New%20Format%20(09.08.2017).pdf) | "VENDOR" and "PURCHASER", survey and sub-division numbers, "NORTH BY" boundaries. It names a real officer, whom we leave out. |
| Sale deed, Karnataka style | [Karnataka registration department, blank deed for a first sale](https://igr.karnataka.gov.in/storage/pdf-files/Sale%20Deed%20(First%20Sale).pdf) | Lettered schedules, occupation and age, Khata number (the property's number in the local tax records), acres and guntas |
| Sale deed, general | [West Bengal registration department, blank model deed](https://wbregistration.gov.in/(S(vobyd5iu4xkwjyhmalclsgl0))/Help/Model_Sale_Deed.doc) | Full party wording with PAN, amount in figures and words, "butted and bounded by", witnesses |
| BESCOM bill | [A redrawn bill with invented values](https://ebbillcalc.com/bescom-bill-explained/) (unofficial) | Section order and labels: RR No. (Revenue Register number, which identifies one electricity connection), Account ID, present and previous reading, surcharge, subsidy, net payable |
| Tamil Nadu bill (TNPDCL, drawn with its old name TANGEDCO) | [A redrawn bill with invented values](https://ebbillcalc.com/tnpdcl-bill-explained/) (unofficial). It links most of its explanations to the regulator's own documents. | The boxes, their order and their labels: Section, Circle, Distribution, Service Connection Number, Invoice No, Tariff applied, Billing cycle, final and initial readings, "Less: Govt subsidy", round off, security deposit. The slab prices and the worked example (380 units gives 1,881.00 energy, 1,035.00 subsidy, 846.00 to pay). We leave out its dark banner and watermark, its helpline row (a real phone number), and "Mobile No" and "Meter No", which it doesn't show. |
| Tamil Nadu slab prices | [Tariff table for Tamil Nadu](https://thediscombill.com/tariffs/tamil-nadu/) (unofficial), from TNERC Tariff Order 6 of 2025 | Price per unit for each range of units. The table gives monthly ranges, and we double them for a two-month bill. |
| Tamil Nadu consumer number | Articles only: [bill fields](https://www.tristarenergy.in/blog/understanding-tangedco-eb-bill), [consumer number](https://subspace.money/pay/tneb-bill-payment), [charges](https://powershutdown.in/tneb-bill-calculator/) (all unofficial) | Two-month cycle, 12-digit consumer number in 2-3-3-4 groups. The redrawn bill shows 2-3-3-3, but these articles and the 12-digit rule agree on 2-3-3-4, so we use that. |
| What any bill must show | [Maharashtra rules, 15.2.4](https://www.mahadiscom.in/consumer/wp-content/uploads/2017/11/SupplyCodeEnglishFinal20_01_2005.pdf) and [Punjab rules, Annexure 6](https://www.pspcl.in/pdfs/twenty-seventeen/07/SupplyCode20242507.pdf) | A check that our fake bills have the fields real ones are required to have |
| Public notice, spreadsheet | None needed | Our own layouts |
| Fonts | [Noto Sans and Noto Serif](https://github.com/notofonts/notofonts.github.io), regular and bold | Both have the ₹ sign. Free to use and share under the SIL Open Font License, kept in `synthetic/fonts/OFL.txt` |

All were read on 14 and 15 Dec 2026. The source files are not copied into this repo, except the fonts.

**Where the Tamil Nadu layout comes from.** The guide's authors say they drew it from a bill that a reader gave them, with all personal details removed and every value invented. We have never seen or used that bill. We saw only the guide's own redrawing, and we copied layout and wording, not values. The Tamil Nadu subsidy is simplified: 200 free units, and 0.25 per unit on the next 200, for up to 500 units, and 100 free units above 500.

## Making sure a fake can't be a real person

| Detail | Rule |
|---|---|
| Aadhaar | Always fails the official checksum |
| PAN | Fourth letter is always D, which no real PAN uses. The brief's own example, `ABCDE1234F`, does the same. |
| GSTIN | Built around one of those PANs |
| TANGEDCO consumer number | Starts with region 00, which isn't among the region codes we found, such as 02, 04 and 08 |
| BESCOM Account ID | Starts with 0000 |
| BESCOM RR No., and all meter numbers | Start with ZZ, a prefix we haven't seen used |
| Survey number | Starts at 9000. Land owners can be looked up online by village and survey number, so a realistic low number could point to a real owner. We think no village goes this high, but found no official limit. |
| Deed document number | Starts at 90,000, for the same reason. Also our judgement, not an official limit. |
| Bank account in a deed | Starts with 0000, at a bank that doesn't exist (see IFSC) |
| Email | Ends in `example.com`, which is reserved for examples |
| IFSC | Bank code `ZZZZ` |
| Phone | Uses the pattern 90000 000xx. India has no range reserved for examples, so this is the weakest rule. |
| Invoice No on the Tamil Nadu bill | `L` then 16 digits starting 00. It identifies one bill, not a person, so it is listed as a lookalike. |
| Names and addresses | Invented combinations. Towns, villages and PIN codes are real, because place names must look right to the detectors. |

**How the names were checked.** On 14 December 2026 we searched the web for every name of two or more words in `synthetic/people.py`, people and relatives alike. Each search was the bare name and nothing else. We replaced 15 that led to a public figure, such as a politician or an actor, or mostly to one known person, such as a college principal. Every replacement was searched for too.

This has limits. We looked only at the first page of results, and fame changes. Common Indian names will always match some private person, and that can't be avoided. What keeps the documents fake is that the name comes with an invented address and with ID numbers that can't be real.

`tests/test_synthetic.py` checks these rules on every template for seeds 1 to 10. It also searches each page for anything shaped like an ID that the answers leave out.

## Why we don't look at real people's documents, even to learn

The brief says not to use real personal data "in this assignment". Learning a layout from a real bill is still using it. Many online samples have a real name, address or number that was never removed, and once we have seen one we can't be sure that none of it ends up in our work. So we use only blank forms, rules and redrawings whose authors say the values are invented. The same reasoning stops us from searching for real bills.

## What we won't use

- **Sample deeds and bills from Scribd, Studocu or property sites.** Several look like real signed documents.
- **Aadhaar and PAN image collections.** The ones we found appear to contain real cards.
- **[Maskara](https://huggingface.co/datasets/somukandula/maskara-indian-pii-200k)**, a made-up text set of Indian personal data, is a possible extra test for the detectors. It would be downloaded for a benchmark, not copied here. We haven't checked it yet.

## Known limits

- No electricity board publishes a blank sample bill that we could find. Both bills follow redrawings on unofficial sites, so real bills will differ. The two-state requirement is met.
- The Tamil Nadu bill is drawn from one redrawing, by one site. Its slab prices come from a second unofficial site, and we doubled them ourselves to cover two months. The simplified subsidy is ours too. A slab is a range of units with its own price: the first units cost least, and each further range costs more.
- The Tamil Nadu bill prints "Fixed charges 0.00", and a dash for electricity tax. The source says homes have no fixed charge in the tariff order, and that it did not find the tax rate for homes. We follow it. It also shows no arrears line, so `arrears` is empty.
- The board is now called TNPDCL, and the bill is headed that way, with "(formerly TANGEDCO)". The answer sheet keeps `board_name` as `TANGEDCO` because the brief does.
- The tariff code `LA1A` comes from the source and is not checked against an official order. The Section, Circle and Distribution names are real places that fit the customer's town, but we did not check them against the board's list of offices.
- Real BESCOM bills round the total to the nearest rupee and can show interest on late payment. Ours do neither, so the total is always the exact sum of the lines. The Tamil Nadu bill does round, on a "Round off (g)" line, so its total can differ from the sum of the other lines by up to 0.50.
- Stamp duty and registration fee are 7% and 2% in the Tamil Nadu deeds, and 5% and 2% in the Karnataka one. These are typical figures, not checked against the current rules.
- Registration stamps, which carry the document number and date, have no official template we could find. Ours follow their usual wording.
- Handwriting, regional language text, and real signatures and photographs are not covered.

Because we write both the documents and the rules, our scores will look better than real life. That's why one bill is made separately by Nish and kept hidden until the rules are finished.
