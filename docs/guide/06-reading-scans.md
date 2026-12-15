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
| **RapidOCR** (as shipped) | 90.5% | **98.4%** | 0.66 s | yes | yes | no (57% of letters) | yes | yes |
| docTR | 90.4% | 96.8% | 2.27 s | no | no | no | no | no |
| Tesseract | not run | not run | not run | not run | not run | not run | not run | not run |

The RapidOCR row was measured **with the settings that ship**: no line classifier, the detector shown 2,000 dots, one line read at a time (an earlier run used RapidOCR's defaults, with the classifier on and a 4,000-dot detector: 98.1%, 1.24 s, and Hindi and Marathi came out below the 80% bar). The numbers, the rule, and the full raw output of the run are in `benchmarks/results/ocr_engines.{md,json,raw.txt}`. Nothing in them was edited by hand. The program writes the files, and its note says so. An earlier version of these files was rewritten by hand after a crash; this run replaced it.

**Why RapidOCR won.** The rule says: most values read wins, but anything within 2 points counts as tied. Then a tie goes to the one with no system install, then to the one with more Indian languages, then to the faster one. RapidOCR read the most. docTR was within 2 points, and needs no system install either, so languages decided it: RapidOCR has working models for four of the five Indian languages tested (Tamil, Telugu, Hindi, Marathi), and docTR's models only read Latin letters. Straightening raised RapidOCR from 90.5% to 98.4%, far more than the 1 point the rule asks for, so it is **on**.

**Tesseract was not run.** It is a program that has to be installed on the machine (`brew install tesseract`), not a Python package, and installing system software needs your OK. I did not install it. Its adapter is written (`benchmarks/candidates/ocr_tesseract.py`) and runs by itself as soon as a `tesseract` program is found. The rule ranks a system install lower, but Tesseract could still win on values read, so this is a gap. Say so plainly if the panel asks. The earlier design trial gave Tesseract 85% on normal scans and 45% on bad ones, but that was a different test.

**Weak numbers, as they are.**
- 1.6% of values (40 of 2,558) were still not read.
- The Indian-language test is three short lines per language, drawn in a macOS font. Kannada read only 57% of the letters, so it is not supported. The service itself carries the **English model only**, because nothing in the service asks for another language yet. The other four languages were measured with models downloaded for the benchmark, not the ones the service ships. Adding one means one more pinned file in `readers/ocr_models.py` and one line in the engine.
- Time per page includes straightening, on one Apple-silicon Mac. After the memory fix a five-page scan took about 4.2 seconds end to end.
- The documents are made up by us, so the benchmark chooses a tool. It does not prove accuracy. The evaluation report will measure the finished system.

## No download at run time

RapidOCR's own habit is to download its models the first time it runs. The service must not touch the network (AGENTS.md rule 3). So:

- `src/padpp/readers/ocr_models.py` lists the two files and their SHA-256 fingerprints. It has no network code, so the reader can import it safely.
- `src/padpp/setup_models.py` is the one file allowed to download. It fetches the two model files into the `models/` folder (set by `PADPP_MODELS_FOLDER`), from a pinned release address, and accepts a file only if its **SHA-256** (a fingerprint of its bytes) matches the one written in the code.
- `src/padpp/readers/ocr_rapidocr.py` loads those two files by full path, after checking the fingerprint again. Missing or changed files give the error code `ocr_unavailable`. It never fetches.

## Untrusted pictures

A scan is a file someone else made. Two attacks to know about: a picture header that *claims* to be 100,000 by 100,000 dots (it unpacks to many gigabytes), and a PDF page 190 inches wide (drawn at 300 dots per inch, it is the same). `src/padpp/readers/page_images.py` handles both:

- It runs in a **child process** (a fresh Python), as the PDF reader does, with a 30 second limit and a 1 GiB memory ceiling. If the child goes over, it is killed and the document is refused with `too_large`.
- Before a picture is unpacked, its size is read from its header and compared with `max_page_pixels` (40 million dots; an A4 page at 300 dpi is 8.7 million). A PDF page's size is checked before it is drawn. The page count is checked against 30.
- The child answers in bytes we check, never in pickle. The parent checks the sizes again and does not trust the child.
- Only error codes leave, never a library's message.

Reading the words (recognition) happens in the worker, not in a child. That is a **known trade-off**. A child per page with its own memory ceiling would protect the worker, but it would load the model (about a second) each time. So recognition is limited in other ways, and its memory is measured and written down here.

**Memory of recognition, as measured** (macOS, Apple silicon, peak of the whole process, 15 Dec 2026):

| | Before the fix | After the fix |
|---|---|---|
| One ordinary scanned bill page (A4, 300 dpi) | 2,455 MB (the reviewer's measure) | 1,050 MB |
| The same page, turned on its side (four reading passes) | not measured | 1,465 MB |
| Three dense deed pages in a row | about 2,200 MB | about 1,520 MB |
| A five-page deed, in one document | not measured | about 1,580 MB |
| The largest page the caps allow (40 million dots, dense text) | about 3,500 MB (3,880 in another run) | about 1,175 MB |

The numbers move by a few hundred MB between runs and machines, and they depend on which packages are installed (a run in an environment that still had the benchmark packages gave lower numbers, which is how an earlier, wrong, measure was made). Those above are all from the plain `uv sync` environment, which is what `uv run padpp` uses.

The memory grows with the picture the detector is shown, and with how many lines are read at once. Three settings keep it down: a page bigger than A4 at 300 dpi (8.7 million dots) is shrunk to that size first (`image_prep.shrink`); the detector is shown at most 2,000 dots on its longer side (`MAX_SIDE`); and one line is read at a time (`REC_BATCH`). A test (`tests/readers/test_ocr_memory.py`) runs each case in a fresh process and fails above 1,800 MB (three dense pages) and 1,500 MB (the largest page). The benchmark was re-run with these settings, so the accuracy numbers below are for what ships.

This is still more than the 1 GiB ceiling that the drawing child has, and it is the same worker that later holds the detector models (Task 10). If the panel asks, say so: recognition is capped but not sandboxed.

Pages the worker holds are also capped: all the drawn pages of one document together may not pass 320 MB (`Limits.max_drawn_bytes`), because a crafted PDF could reuse one noisy picture on 30 large pages.

## Odd pictures, and pages that gave nothing

- A **16-bit grey** picture (a scanner or camera saves dots from 0 to 65,535) used to be read as a blank white page, because the usual conversion cuts every value above 255 to white. `page_images._grey` now scales such pictures down to 8 bits first.
- A scanned page that gives no text is no longer silently empty. The result gets a `page_not_read` warning, and the `read` step of the trace says how many pages were `unread_pages`.

## Models missing on a fresh checkout

The `models/` folder is not in git. Tests that need to read a scan are **skipped, with the reason**, when the OCR models are not there, and the requirement report shows them as "not checked", not "met". `uv run padpp` will fetch them at start once Task 10's startup step is joined to this one (not done yet).

## Retrying

OCR can fail for reasons that go away (a busy machine). A failure is tried again, three tries in all, waiting 1 second and then 2 seconds. If it still fails, the job fails with the code `ocr_failed` and is not put back in the queue. A failure that has a code of its own (`unsupported_language`, `ocr_unavailable`) is not retried, because it would only come back. The waits use the same `sleep` that tests can replace, so no test really waits.

## Files to open first

1. `src/padpp/readers/document.py`: where a PDF page with no text, or a picture, goes to OCR.
2. `src/padpp/readers/image_prep.py`: straighten and turn.
3. `src/padpp/readers/ocr.py`: retrying, and one page read.
4. `src/padpp/readers/ocr_rapidocr.py`, `ocr_models.py` and `src/padpp/setup_models.py`.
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
- **What about other Indian languages?** The engine read Tamil, Telugu, Hindi and Marathi well in a small test, and Kannada badly (57%). Only English is switched on, since no document is routed by language yet.
- **How are word positions used?** Each word keeps its box, for blacking out images later. They are in dots of the page as it was read, after straightening and turning, so a later step that draws on the original must map them back. That is not done yet.
