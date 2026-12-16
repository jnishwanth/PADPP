"""What several test files share: the leak check, comparing a result with the truth, and
awkward documents. tests/test_helpers.py tests these, because a helper that misses a mistake
would hide it everywhere.
"""

import csv
import functools
import io
import itertools
import json
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pypdfium2
import pytest
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import KeepTogether, Paragraph, Table

from synthetic import bill_bescom, bill_tangedco, deeds, notices
from synthetic.bills import BODY
from synthetic.common import Truth, text
from synthetic.generate import TEMPLATES, Sample, draw
from tests.plugin import pending

# ---- Which samples can be read, and when ----

# The task that teaches the service to read each sample. When it is done, delete the line.
NOT_READ_YET = {}


def each_sample(built_in: int = 0) -> list:
    """Every sample, for a test of something Task `built_in` adds. Each one is pending until
    both that and the reading of the sample are built."""
    params = []
    for template in TEMPLATES:
        task = max(built_in, NOT_READ_YET.get(template, 0))
        params.append(pytest.param(template, marks=[pending(f"Task {task}")] if task else []))
    return params


# ---- Was the document really processed? ----


def assert_processed(
    body: dict, truth: Truth, *, warnings: Iterable[str] = (), has_fields: bool = True
) -> None:
    """Fail unless the service really read this document.

    A test that asks nothing of an unread document passes for it without proving anything: an
    unknown or failed document holds no private value, is never sent to an LLM, and is RESTRICTED.
    Call this first. The document must be `completed`, of the type the truth says, with at least
    one field that has a value (unless the rules were switched off: `has_fields=False`), and with
    each of these warning codes.
    """
    assert body.get("status") == "completed", (body.get("status"), body.get("error"))
    assert body.get("document_type") == truth.doc_type, body.get("document_type")
    if has_fields:
        shown = flat_fields(body).values()
        assert any(field["value"] is not None for field in shown), "no field has a value"
    codes = [warning["code"] for warning in body.get("warnings", [])]
    for wanted in warnings:
        assert wanted in codes, f"no {wanted!r} warning, only {codes}"


# ---- The leak check ----


def assert_no_pii(words: str, truth: Truth) -> None:
    """Fail if any private value in the truth can be seen in these words.

    Case, spaces and punctuation don't hide a value. What counts as seeing each kind:

    - A name: the whole name, or any part of four or more letters as a word by itself.
    - An address: the whole address, or its building or street.
    - An Aadhaar number: the whole number, or any eight digits in a row from it, wherever the
      masking Xs sit. Only the last four may show: a mask that shows any other digit of it,
      in its place, such as XXXX-7736-XXXX, is a leak too.
    - An amount or an extent: its number, standing alone. The 872 in 1,872.00 is not a leak.
    - Anything else: the whole value. One under eight characters must not be part of a longer
      number or word, because six digits in a row can turn up by chance.
    """
    for kind, value, seen in _leaks(words, truth):
        raise AssertionError(f"the {kind} {value!r} can be seen: ...{seen}...")


MIN_RUN = 6  # printable characters in a row, for a stretch of bytes to count as text


def readable_text(data: bytes) -> str:
    """The runs of readable text in these bytes, one to a line, like the Unix `strings` tool.

    Ciphertext and database pages are random bytes. Searched as they are, a name part of four
    letters turns up in them by chance now and then, which is no leak. Text stored as UTF-8 (ASCII,
    Tamil, Devanagari) is kept whole, so a stored value is still found. The data is decoded as UTF-8
    with the bad bytes replaced; a run ends at a replacement character, a control character or any
    other character that does not print, and one under `MIN_RUN` characters is dropped.
    """
    text = data.decode("utf-8", errors="replace")
    runs = []
    for printable, group in itertools.groupby(
        text, key=lambda c: c.isprintable() and c != "\ufffd"
    ):
        if printable:
            run = "".join(group)
            if len(run) >= MIN_RUN:
                runs.append(run)
    return "\n".join(runs)


def storage_text(folder: Path) -> str:
    """The readable text of every file in the folder, for `assert_no_pii` on what is stored."""
    return "\n".join(
        readable_text(path.read_bytes()) for path in sorted(folder.rglob("*")) if path.is_file()
    )


def leaked_values(words: str, truth: Truth) -> list[tuple[str, str]]:
    """Each (kind, value) of the truth that can be seen in these words, by the rules above."""
    return [(kind, value) for kind, value, _seen in _leaks(words, truth)]


def _leaks(words: str, truth: Truth) -> Iterator[tuple[str, str, str]]:
    words = _plain(words)
    squashed = _squash(words)
    for kind, value in truth.pii:
        for seen in _sightings(kind, _plain(value), words, squashed):
            yield kind, value, seen
            break


LONG = 8  # characters. Longer values are searched for anywhere, even inside other words.


def _plain(words: str) -> str:
    """Lower case, with the line breaks and letters that JSON escapes put back."""
    words = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), words)
    words = re.sub(r"\\[nrt]", " ", words)
    return unicodedata.normalize("NFKC", words).casefold()


def _squash(words: str) -> str:
    """Letters and digits only."""
    return re.sub(r"[\W_]+", "", words)


def _sightings(kind: str, value: str, words: str, squashed: str) -> Iterator[str]:
    numbers = re.findall(r"\d[\d,]*", value)
    if kind in ("AMOUNT", "EXTENT") and len(numbers) == 1:
        yield from _number_alone(numbers[0].replace(",", ""), words)
        return

    if len(_squash(value)) >= LONG:
        yield from _anywhere(value, squashed)
    else:
        yield from _by_itself(value, words)

    if kind == "PERSON":
        # D'Souza is looked for as "souza" and as "dsouza".
        parts = set(re.findall(r"[^\W\d_]+", value)) | {_squash(word) for word in value.split()}
        for part in parts:
            if len(part) >= 4:
                yield from _by_itself(part, words)
    elif kind == "ADDRESS":
        # The town and the district at the end may be shown elsewhere in a document. A short
        # address ("NO. 12/4, MANDOVI LANE, PANAJI - 403001") has only a town, so its street counts.
        parts = value.split(",")
        for part in parts[: -2 if len(parts) >= 4 else -1]:
            if len(_squash(part)) >= LONG:
                yield from _anywhere(part, squashed)
    elif kind == "AADHAAR":
        # A mask that hides the wrong digits ("XXXX-7736-1094") must not pass for one that hides eight.
        digits = _squash(value)
        for start in range(len(digits) - 7):
            yield from _anywhere(digits[start : start + 8], squashed)
        yield from _wrong_mask(digits, words)


# Twelve digits or X's, in groups or not: how a masked Aadhaar number looks.
_MASKED = re.compile(r"(?<![\dx])([\dx]{4})[ -]*([\dx]{4})[ -]*([\dx]{4})(?![\dx])")


def _wrong_mask(digits: str, words: str) -> Iterator[str]:
    """A number that is part masked and still shows a digit of this one before the last four.
    XXXX-XXXX-1094 is the only way to show it: any other four digits shown give it away."""
    for found in _MASKED.finditer(words):
        shape = "".join(found.groups())
        if "x" not in shape:
            continue  # a plain twelve-digit number is another number, or caught above
        if any(
            seen == real for seen, real in zip(shape[:8], digits[:8], strict=True) if seen != "x"
        ):
            yield _around(found, words)


def _anywhere(value: str, squashed: str) -> Iterator[str]:
    value = _squash(value)
    at = squashed.find(value)
    if at >= 0:
        yield squashed[max(0, at - 20) : at + len(value) + 20]


def _by_itself(value: str, words: str) -> Iterator[str]:
    for found in _pattern_by_itself(_squash(value)).finditer(words):
        # 5,600.66 is money, not the PIN code 560066.
        if not re.fullmatch(r"[\d,]+\.\d\d", found[0]):
            yield _around(found, words)


@functools.cache
def _pattern_by_itself(value: str) -> re.Pattern:
    """The value with anything between its characters, but not inside a longer number or word."""
    letter, digit = r"[^\W\d_]", r"\d"
    if value.isalpha():
        before = rf"(?<!{letter})"
    else:
        # A code that starts with letters may follow a word directly, as in RRNo.ZZ83798.
        before = rf"(?<!{digit})" if value[0].isdigit() else ""
    after = rf"(?!{digit if value[-1].isdigit() else letter})"
    return re.compile(before + r"[\W_]*".join(map(re.escape, value)) + after)


_NUMBER = re.compile(
    r"(?<![^\W_])(?<!\d[.,])"  # not part of a word, a code or a longer number
    r"(?:rs\.?|inr|₹)?\s*"
    r"(\d[\d,]*)(?:\.(\d+))?"
    r"(?![^\W_])"
)


def _number_alone(digits: str, words: str) -> Iterator[str]:
    for found in _NUMBER.finditer(words):
        whole, fraction = found[1].replace(",", ""), found[2] or ""
        if whole == digits and not fraction.strip("0"):
            yield _around(found, words)


def _around(found: re.Match, words: str) -> str:
    return words[max(0, found.start() - 20) : found.end() + 20]


# ---- Comparing a result with the truth ----


def mask_aadhaar(number: str) -> str:
    return f"XXXX-XXXX-{number[-4:]}"


def mask_pan(number: str) -> str:
    """ABCDE5678F is shown as XXXXX5678X."""
    return f"XXXXX{number[5:9]}X"


def as_json(name: str, value: object) -> object:
    """A truth value as the service writes it for someone allowed to see it. Nobody is ever
    shown a full Aadhaar number."""
    if value is None:
        return None
    # The price in words is an amount too, so that it can be compared with the price in figures.
    if isinstance(value, Decimal) or name == "consideration_in_words":
        return f"{value:.2f}"
    if isinstance(value, date):
        return value.isoformat()
    return mask_aadhaar(value) if name.endswith(".aadhaar") else value


def flat_fields(body: dict) -> dict[str, dict]:
    """extracted_fields["sellers"][0]["name"] becomes "sellers.0.name", as in the truth."""

    def walk(name: str, node: object) -> Iterator[tuple[str, dict]]:
        if isinstance(node, dict) and "value" in node:
            yield name, node
        elif isinstance(node, dict | list):
            inside = node.items() if isinstance(node, dict) else enumerate(node)
            for key, child in inside:
                yield from walk(f"{name}.{key}" if name else str(key), child)
        else:
            raise AssertionError(f"{name} is {node!r}, not a field with a value")

    return dict(walk("", body["extracted_fields"]))


def wrong_fields(body: dict, truth: Truth, *only: str) -> dict[str, tuple[object, object]]:
    """Each field that differs from the truth, with what we got and what is right.

    `only` picks some fields: "sellers" covers everything about every seller. A field the
    document doesn't show must be empty, and a person who isn't in the truth counts as wrong.
    """
    got = {name: field["value"] for name, field in flat_fields(body).items()}
    want = {name: as_json(name, value) for name, value in truth.fields.items()}
    for wanted in only:
        if not any(_is_under(name, wanted) for name in want):
            raise ValueError(f"the truth has no field called {wanted!r}")
    return {
        name: (got.get(name), want.get(name))
        for name in want | got
        if not only or any(_is_under(name, wanted) for wanted in only)
        if not _same(got.get(name), want.get(name))
    }


def _is_under(name: str, wanted: str) -> bool:
    return name == wanted or name.startswith(wanted + ".")


def _same(got: object, want: object) -> bool:
    # 245 and "245" differ, and so do 245 and 245.0 when the contract says text or whole number.
    return type(got) is type(want) and got == want


def share_right(body: dict, truth: Truth, *only: str) -> float:
    """The share of fields that are right, out of those printed or returned. A field that is
    rightly empty doesn't count, or an empty result would score points."""
    wrong = wrong_fields(body, truth, *only)
    names = {n for n, f in flat_fields(body).items() if f["value"] is not None}
    names |= {n for n, value in truth.fields.items() if value is not None}
    names = {n for n in names if not only or any(_is_under(n, wanted) for wanted in only)}
    return len(names - set(wrong)) / len(names)


# ---- Awkward documents ----


def digital(template: str, seed: int) -> Sample:
    """The document before any scanning, so a test of the rules isn't also a test of the OCR."""
    return Sample(f"{template}.pdf", *draw(template, seed))


def redraw(
    template: str, seed: int, swap: dict[str, str] | None = None, add: str | None = None
) -> Sample:
    """The digital document with some printed words swapped, or a line added at the end.

    The truth is still the original's. A test that changes an answer must change it there too.
    """
    swap = swap or {}
    used: set[str] = set()

    def new_words(old: str, whole: bool) -> str:
        for find, put in swap.items():
            # In a sentence the words may be anywhere. A table cell must match as a whole, or
            # swapping 104 would also change "104 kWh at Rs 5.80".
            found = old == find if whole else re.search(rf"(?<!\w){re.escape(find)}(?!\w)", old)
            if found:
                used.add(find)
                old = old.replace(find, put)
        return old

    def changed(part: object) -> object:
        if isinstance(part, str):
            return new_words(part, whole=True)
        if isinstance(part, Paragraph):
            old = part.getPlainText()
            new = new_words(old, whole=False)
            return part if new == old else text(new, part.style)
        if isinstance(part, list | tuple):
            return [changed(p) for p in part]
        if isinstance(part, Table):
            part._cellvalues = [changed(row) for row in part._cellvalues]
        elif isinstance(part, KeepTogether):
            part._content = changed(part._content)
        return part

    def make_changed_pdf(story: list, *args, **kwargs) -> bytes:
        return make_pdf(changed(story) + ([text(add, BODY)] if add else []), *args, **kwargs)

    make_pdf = bill_bescom.make_pdf
    with (
        patch.object(bill_bescom, "make_pdf", make_changed_pdf),
        patch.object(bill_tangedco, "make_pdf", make_changed_pdf),
        patch.object(deeds, "make_pdf", make_changed_pdf),
        patch.object(notices, "make_pdf", make_changed_pdf),
    ):
        sample = digital(template, seed)
    if set(swap) != used:
        raise ValueError(f"{set(swap) - used} is printed nowhere in {template} {seed}")
    return sample


def page_texts(pdf: bytes) -> list[str]:
    return [page.get_textpage().get_text_range() for page in pypdfium2.PdfDocument(pdf)]


def as_image(sample: Sample, kind: str = "PNG", turn: int = 0, tilt: float = 0) -> Sample:
    """The first page as a picture, turned by a quarter, half or three quarters, or tilted."""
    page = pypdfium2.PdfDocument(sample.data)[0]
    picture = page.render(scale=200 / 72, grayscale=True).to_pil()
    picture = picture.rotate(turn + tilt, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    file = io.BytesIO()
    picture.save(file, kind)
    return replace(sample, name=f"{sample.name}.{kind.lower()}", data=file.getvalue())


def as_docx(sample: Sample) -> Sample:
    """The words of a digital PDF as a Word file, one paragraph for each printed line."""
    import docx

    document = docx.Document()
    for page in page_texts(sample.data):
        for line in page.splitlines():
            document.add_paragraph(line)
    file = io.BytesIO()
    document.save(file)
    return replace(sample, name=f"{sample.name}.docx", data=file.getvalue())


def joined(*parts: tuple[bytes, list[int]]) -> bytes:
    """One PDF made of pages from several. Each part is a PDF and the page numbers to take."""
    new = pypdfium2.PdfDocument.new()
    for pdf, pages in parts:
        new.import_pages(pypdfium2.PdfDocument(pdf), pages)
    file = io.BytesIO()
    new.save(file)
    return file.getvalue()


def table_as(sample: Sample, kind: str, rename: dict[str, str] | None = None) -> Sample:
    """The same spreadsheet as csv, json or xlsx, with some of its headings changed."""
    rename = rename or {}
    headings, *rows = openpyxl.load_workbook(io.BytesIO(sample.data)).active.values
    headings = [rename.get(heading, heading) for heading in headings]

    def plain(value: object) -> object:
        if isinstance(value, datetime):
            return value.strftime("%d-%m-%Y")
        return "" if value is None else value

    if kind == "csv":
        lines = io.StringIO()
        csv.writer(lines).writerows([headings, *[[plain(v) for v in row] for row in rows]])
        data = lines.getvalue().encode()
    elif kind == "json":
        objects = [dict(zip(headings, map(plain, row), strict=True)) for row in rows]
        data = json.dumps(objects, ensure_ascii=False).encode()
    else:
        book = openpyxl.Workbook()
        for row in (headings, *rows):
            book.active.append(row)
        file = io.BytesIO()
        book.save(file)
        data = file.getvalue()
    columns = {rename.get(n, n): kind for n, kind in sample.truth.fields["columns"].items()}
    truth = replace(sample.truth, fields=sample.truth.fields | {"columns": columns})
    return Sample(f"{sample.name}.{kind}", data, truth)


def pdf_of(*lines: str | tuple[str, ...], picture: Image.Image | None = None) -> bytes:
    """A one-page PDF with one line of text each. A tuple is spread over columns."""
    file = io.BytesIO()
    canvas = Canvas(file, pagesize=A4, invariant=1)
    for number, line in enumerate(lines):
        for column, words in enumerate([line] if isinstance(line, str) else line):
            canvas.drawString(60 + 230 * column, 780 - 20 * number, words)
    if picture:
        canvas.drawInlineImage(picture, 60, 60, 200, 200)
    canvas.save()
    return file.getvalue()


# ---- A detector that finds nothing ----


class Blind:
    """A detector that never finds anything. A finder built from it hides only the values it is
    told of (`known`) and the long numbers nobody explained. (An empty list of detectors is no
    use: Presidio then loads its own, which know nothing of India.)"""

    name = "blind"

    def __init__(self):
        from padpp.privacy.detectors.base import Rank

        self.rank = Rank.NAME

    def find(self, text, language):
        return []
