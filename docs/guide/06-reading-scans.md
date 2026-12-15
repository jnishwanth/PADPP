# Page 6: Reading scans and photos

This page covers the sixth milestone: Task 15. Before it, the service could read only documents that have real text inside them (a "digital" PDF or a Word file). Now it can also read a scanned PDF, and a photo of a page (PNG or JPEG).

## What a scan is, and what OCR does

A scanned PDF has no text inside. Each page is a **picture** of a page. If you try to select a word in it, you cannot. So our PDF reader finds almost nothing, and the service marks that page `is_scan`.

**OCR** (optical character recognition) is the step that turns the picture back into words. It works in two parts:

1. **Detection.** The program finds where the lines and words are in the picture, and draws a box round each.
2. **Recognition.** For each box it works out which letters are in it, and how sure it is. That sureness is the **confidence**, a number from 0 to 1.

We keep the box and the confidence of every word, as we do for a digital PDF. The same `layout.py` that builds text for a PDF builds it for a scan, so the bill rules do not know or care where the words came from.

## Tilt and turn

A scanner or a phone camera leaves a page a little crooked, or lying on its side. OCR reads along lines, so a crooked or sideways page is read badly. Before and during reading we put the page right. Both steps are in `src/padpp/readers/image_prep.py`.

**Straightening (tilt).** We try every lean from -5 to +5 degrees, in steps of a quarter degree, on a small copy of the page (800 dots along its longer side, so it is quick). For each lean we add up the dark ink in each row of dots. On a level page, rows of text are very dark and the gaps between them are white, so the totals swing far up and down. On a leaning page every row cuts through two lines and the totals blur. We keep the lean where the swing is greatest, and turn the real page by that. A page where no lean is clearly better than none (a blank page, one on its side) is left alone. This needs no OCR, no model, and takes a fraction of a second.

**Turning (a quarter, half or three quarters).** We read the page as it lies. If the average confidence is below 0.8, the page may be turned, so we try the other three turns and keep the one that reads best. One extra rule, which I found by testing: a page lying on its side can read with a *high* confidence, because RapidOCR turns every line it finds before it reads it. But the boxes of its words come out tall instead of wide, because the letters run down the page. So if most long words have tall boxes, we turn the page too. Without this, the 270 degree test failed: the words were all there, but in the wrong order, so the rules could not use them.

## The benchmark: how the OCR engine was chosen

Three candidates were tried: RapidOCR, Tesseract and docTR. The rule for choosing was written into `benchmarks/ocr_engines.py` **before** it was run (commit `d02eeab`), so that nobody can say it was chosen after the numbers were known.

The documents were fake: every printable template (both bills, three deeds, the notice), 5 seeds each, each scanned at two levels, `scan` (a normal scan) and `bad` (more tilt, blur, noise and a lower resolution). That is 60 documents and 2,558 values to find. Every page was read as it is, and again after straightening.

| Engine | Values read, as is | Values read, straightened | Time per page | Tamil | Telugu | Kannada | Hindi | Marathi |
|---|---|---|---|---|---|---|---|---|
| **RapidOCR** | 90.6% | **98.1%** | 1.24 s | yes | yes | no | no | no |
| docTR | 90.4% | 96.8% | 2.21 s | no | no | no | no | no |
| Tesseract | not run | not run | not run | not run | not run | not run | not run | not run |

**Why RapidOCR won.** The rule says: most values read wins, but anything within 2 points counts as tied. Then a tie goes to the one with no system install, then to the one with more Indian languages, then to the faster one. RapidOCR read the most. docTR was within 2 points, and needs no system install either, so languages decided it: RapidOCR has working models for Tamil and Telugu, and docTR's models only read Latin letters. Straightening raised RapidOCR from 90.6% to 98.1%, far more than the 1 point the rule asks for, so it is **on**.

**Tesseract was not run.** It is a program that has to be installed on the machine (`brew install tesseract`), not a Python package, and installing system software needs your OK. I did not install it. Its adapter is written (`benchmarks/candidates/ocr_tesseract.py`) and runs by itself as soon as a `tesseract` program is found. The rule ranks a system install lower, but Tesseract could still win on values read, so this is a gap. Say so plainly if the panel asks. The earlier design trial gave Tesseract 85% on normal scans and 45% on bad ones, but that was a different test.

**Weak numbers, as they are.**
- 2% of values (48 of 2,558) were still not read.
- The Indian-language test is three short lines per language, drawn in a macOS font. Hindi and Marathi read only half to three quarters of the letters, and Kannada came out as the wrong letters. The service itself carries the **English model only**, because nothing in the service asks for another language yet. Adding one means one more pinned file in `setup_models.py` and one line in the engine.
- Time per page includes straightening, on one Apple-silicon Mac. A five-page scan took about 7.8 seconds end to end; one bill about 2 seconds.
- The documents are made up by us, so the benchmark chooses a tool. It does not prove accuracy. The evaluation report will measure the finished system.

## No download at run time

RapidOCR's own habit is to download its models the first time it runs. The service must not touch the network (AGENTS.md rule 3). So:

- `src/padpp/setup_models.py` is the one file allowed to download. It fetches the two model files into the `models/` folder (set by `PADPP_MODELS_FOLDER`), from a pinned release address, and accepts a file only if its **SHA-256** (a fingerprint of its bytes) matches the one written in the code.
- `src/padpp/readers/ocr_rapidocr.py` loads those two files by full path, after checking the fingerprint again. Missing or changed files give the error code `ocr_unavailable`. It never fetches.

## Untrusted pictures

A scan is a file someone else made. Two attacks to know about: a picture header that *claims* to be 100,000 by 100,000 dots (it unpacks to many gigabytes), and a PDF page 190 inches wide (drawn at 300 dots per inch, it is the same). `src/padpp/readers/page_images.py` handles both:

- It runs in a **child process** (a fresh Python), as the PDF reader does, with a 30 second limit and a 1 GiB memory ceiling. If the child goes over, it is killed and the document is refused with `too_large`.
- Before a picture is unpacked, its size is read from its header and compared with `max_page_pixels` (40 million dots; an A4 page at 300 dpi is 8.7 million). A PDF page's size is checked before it is drawn. The page count is checked against 30.
- The child answers in bytes we check, never in pickle. The parent checks the sizes again and does not trust the child.
- Only error codes leave, never a library's message.

Reading the words (recognition) happens in the worker, not in a child. Its input has already been capped, and the job's own 300 second limit covers it. That is a gap to know about: a child per page would add about a second of model loading each time.

## Retrying

OCR can fail for reasons that go away (a busy machine). A failure is tried again, three tries in all, waiting 1 second and then 2 seconds. If it still fails, the job fails with the code `ocr_failed` and is not put back in the queue. A failure that has a code of its own (`unsupported_language`, `ocr_unavailable`) is not retried, because it would only come back. The waits use the same `sleep` that tests can replace, so no test really waits.

## Files to open first

1. `src/padpp/readers/document.py`: where a PDF page with no text, or a picture, goes to OCR.
2. `src/padpp/readers/image_prep.py`: straighten and turn.
3. `src/padpp/readers/ocr.py`: retrying, and one page read.
4. `src/padpp/readers/ocr_rapidocr.py` and `src/padpp/setup_models.py`.
5. `src/padpp/readers/page_images.py`: the limited child.
6. `benchmarks/ocr_engines.py` (the rule is at the top), then `benchmarks/results/ocr_engines.md`.
7. `tests/readers/test_scans.py`, `test_upright.py`, `test_straighten.py`, `test_scan_limits.py`.

## Try it

```
uv run python -c "from pathlib import Path; from padpp.setup_models import ensure_models; ensure_models(Path('models'))"
uv run pytest tests/readers -q
uv run pytest tests/acceptance -q -k "scan or ocr or turned"
uv run --group benchmarks python -m benchmarks.ocr_engines     # about half an hour; downloads docTR and its weights
```

Then run `uv run padpp` and upload `samples/bill_tangedco_scan.pdf`.

## What the panel might ask

- **Why not just send the picture to an LLM that can read images?** The picture holds the personal details. We must read it locally, so that only cleaned text can ever go outside.
- **Why did you not pick Tesseract?** It was not run: it needs a system install and I did not have your OK to install one. The code is ready. The result for it is "not run", not "lost".
- **How do you know the OCR is accurate?** We do not claim that. On made-up scans, 98% of values were read. Those are our own documents, so it is enough to choose a tool and no more.
- **What if someone uploads a huge image?** Its header is checked before it is unpacked, it is drawn in a child with a time and memory limit, and it is refused with `too_large`. There is a test for each check, and each test fails if only that check is removed.
- **Does OCR put personal details in the logs?** No. The libraries' loggers are silenced, errors leave as a code only, and a test checks that nothing is printed or logged while a scan is read.
- **What about other Indian languages?** The engine can do Tamil and Telugu (measured). Hindi, Marathi and Kannada did not read well. Only English is switched on, since no document is routed by language yet.
- **How are word positions used?** Each word keeps its box, for blacking out images later. They are in dots of the page as it was read, after straightening and turning, so a later step that draws on the original must map them back. That is not done yet.
