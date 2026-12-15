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


# ---- Files built object by object, for tricks that need a particular structure ----

_FONT = b"/Font<</F1 5 0 R>>"
_TEXT_OBJECT = b"BT /F1 6 Tf 10 700 Td (hi there everyone this is text) Tj ET"


def assemble(objects: dict[int, bytes]) -> bytes:
    """A PDF from numbered object bodies. Object 1 is the catalog."""
    out = b"%PDF-1.5\n"
    offsets = {}
    for number, body in sorted(objects.items()):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    size = max(objects) + 1
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    out += b"".join(b"%010d 00000 n \n" % offsets.get(n, 0) for n in range(1, size))
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (size, table)
    return out


def _flate(data: bytes, extra: bytes = b"") -> bytes:
    packed = zlib.compress(data, 9)
    return (
        b"<<%s/Filter/FlateDecode/Length %d>>\nstream\n" % (extra, len(packed))
        + packed
        + b"\nendstream"
    )


def _page(content: bytes, resources: bytes, extra: dict[int, bytes] | None = None) -> bytes:
    return assemble(
        {
            1: b"<</Type/Catalog/Pages 2 0 R>>",
            2: b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            3: b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources"
            + resources
            + b">>",
            4: _flate(content),
            5: b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            **(extra or {}),
        }
    )


_FORM = b"/Type/XObject/Subtype/Form/BBox[0 0 612 792]"


def stacked(characters: int) -> bytes:
    """Negative character spacing moves each letter back by its own width, so that a string of
    this many letters is drawn on one spot. One object, and under 2 MB of content."""
    body = b"BT /F1 6 Tf -3.336 Tc 10 700 Td (" + b"a" * characters + b") Tj ET"
    return _page(body, b"<<" + _FONT + b">>")


def form_drawn(characters: int, times: int) -> bytes:
    """A form holding one string of this many letters, drawn this many times."""
    form = _flate(b"BT /F1 6 Tf 10 700 Td (" + b"a" * characters + b") Tj ET", _FORM)
    resources = b"<<" + _FONT + b"/XObject<</X0 6 0 R>>>>"
    return _page(b"/X0 Do\n" * times, resources, {6: form})


def forms_nested(depth: int, fan: int) -> bytes:
    """Each form draws the next `fan` times, down to a form with a little text. The page
    draws the first one once, so the text is drawn fan to the power of depth minus one."""
    objects = {}
    for level in range(depth):
        number = 10 + level
        if level < depth - 1:
            body, resources = b"/X Do\n" * fan, b"<</XObject<</X %d 0 R>>>>" % (number + 1)
        else:
            body, resources = _TEXT_OBJECT, b"<<" + _FONT + b">>"
        objects[number] = _flate(body, _FORM + b"/Resources" + resources)
    return _page(b"/X Do", b"<<" + _FONT + b"/XObject<</X 10 0 R>>>>", objects)


def _with_object_6(body: bytes, uses_it: bool, extra: dict[int, bytes] | None = None) -> bytes:
    content = _TEXT_OBJECT + (b" /X Do" if uses_it else b"")
    resources = b"<<" + _FONT + b"/XObject<</X 6 0 R>>>>"
    return _page(content, resources, {6: body, **(extra or {})})


def refers_to_itself(uses_it: bool) -> bytes:
    """Object 6, a resource, is the reference `6 0 R`: it stands for itself and never ends."""
    return _with_object_6(b"6 0 R", uses_it)


def reference_loop() -> bytes:
    """Objects 6 and 7 each stand for the other."""
    return _with_object_6(b"7 0 R", True, {7: b"6 0 R"})


def form_drawing_itself() -> bytes:
    """A form that draws itself."""
    resources = b"/Resources<</Font<</F1 5 0 R>>/XObject<</X 6 0 R>>>>"
    form = _flate(b"/X Do BT /F1 6 Tf (a) Tj ET", _FORM + resources)
    return _with_object_6(form, True)


def warning_pdf() -> bytes:
    """A page whose colour setting names a word, which makes pdfminer log a warning that quotes
    it. Here the word is a name, as if it were a person's."""
    body = b"/DeviceGray cs /Lakshmikanth sc 1 g BT /F1 6 Tf 10 700 Td (Lakshmikanth Gowda) Tj ET"
    return _page(body, b"<<" + _FONT + b"/ColorSpace<</CS1 [/Foo]>>>>")
