"""Small PDFs that hold far too much, written by hand so that the page's content is exactly
what a test says. reportlab would not write 400 million characters of one string."""

import zlib
from collections.abc import Iterable

HEAD = b"BT /F1 6 Tf\n"
TAIL = b"ET"


def deflated(chunks: Iterable[bytes]) -> bytes:
    """The chunks compressed one after another, so that the whole is never in memory."""
    packer = zlib.compressobj(6)
    return b"".join(packer.compress(chunk) for chunk in chunks) + packer.flush()


def repeated(piece: bytes, times: int, step: int = 1_000_000) -> Iterable[bytes]:
    for done in range(0, times, step):
        yield piece * min(step, times - done)


def pdf_with(
    content: bytes, forms: dict[str, bytes] | None = None, filter: bytes = b"/FlateDecode"
) -> bytes:
    """A one-page PDF. `content` is the page's stream, already encoded to match `filter`,
    which is the PDF text of the /Filter entry, or empty for none. `forms` are form XObjects, name to compressed stream, that
    the page can draw with `/name Do`."""
    forms = forms or {}
    names = b" ".join(b"/%s %d 0 R" % (name.encode(), 6 + i) for i, name in enumerate(forms))
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>/XObject<<" + names + b">>>>>>",
        _stream(content, filter),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
        *[
            _stream(data, b"/FlateDecode", b"/Type/XObject/Subtype/Form/BBox[0 0 612 792]")
            for data in forms.values()
        ],
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % at for at in offsets)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, table)
    return out


def _stream(data: bytes, filter: bytes, extra: bytes = b"") -> bytes:
    named = b"/Filter %s" % filter if filter else b""
    return b"<<%s %s/Length %d>>\nstream\n" % (extra, named, len(data)) + data + b"\nendstream"


def page_of(body: Iterable[bytes]) -> bytes:
    """A page whose content is the text object made of `body`, compressed."""
    return pdf_with(deflated([HEAD, *body, TAIL]))


def overlapping(lines: int) -> bytes:
    """The same two letters drawn on the same spot again and again. pdfium merges them;
    pdfminer keeps each."""
    return page_of(repeated(b"1 0 0 1 10 700 Tm (a b) Tj\n", lines))


def moving(lines: int) -> bytes:
    """Each line a little lower than the one before, so that nothing is merged."""
    return page_of(
        f"1 0 0 1 10 {700 - (n % 100) * 0.001:.3f} Tm (a b) Tj\n".encode() for n in range(lines)
    )


def one_string(characters: int) -> bytes:
    """A single string of this many characters: one object, but a huge one."""
    return page_of([b"1 0 0 1 10 700 Tm (", *repeated(b"x", characters, 4_000_000), b") Tj\n"])


def many_objects(count: int) -> bytes:
    """Short, so the content stays small, but with many text objects."""
    return page_of(repeated(b"(a) Tj\n", count))


def drawing_a_form(characters: int) -> bytes:
    """A page whose own content is one line, and which draws a form holding the huge string."""
    form = deflated(
        [HEAD, b"1 0 0 1 10 700 Tm (", *repeated(b"x", characters, 4_000_000), b") Tj\n", TAIL]
    )
    return pdf_with(deflated([b"/Fm1 Do\n"]), {"Fm1": form})
