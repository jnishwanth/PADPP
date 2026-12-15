"""The safety net hides what no detector explained, unless the caller says it is public."""

from padpp.models import Kind
from padpp.privacy.leftovers import find_leftovers


def leftovers(text: str, allowed=frozenset()):
    return find_leftovers(text, bytearray(len(text)), frozenset(allowed))


def test_a_code_nobody_explained_is_hidden():
    [found] = leftovers("No: RD/83/NJFJ/2026 end")
    assert found.kind == Kind.CODE


def test_a_code_the_caller_allowed_is_left_alone():
    # A notice's own reference number is public. Only the exact text is freed.
    assert leftovers("No: RD/83/NJFJ/2026 end", {"RD/83/NJFJ/2026"}) == []
    assert [f.kind for f in leftovers("No: RD/83/NJFJ/2027 end", {"RD/83/NJFJ/2026"})] == [
        Kind.CODE
    ]


def test_a_number_with_separators_is_hidden_unless_its_exact_text_is_allowed():
    assert [f.kind for f in leftovers("G.O. No. 123/2026 end")] == [Kind.NUMBER]
    assert leftovers("G.O. No. 123/2026 end", {"123/2026"}) == []
    assert [f.kind for f in leftovers("G.O. No. 123/2027 end", {"123/2026"})] == [Kind.NUMBER]


def test_a_value_allowed_as_printed_with_an_en_dash_is_still_left_alone():
    # The safety net reads an en dash as "-", but the caller names the text as the page prints it.
    assert leftovers("No: RD/83–NJFJ/2026 end", {"RD/83–NJFJ/2026"}) == []
    assert leftovers("G.O. No. 123–2026 end", {"123–2026"}) == []
    assert [f.kind for f in leftovers("G.O. No. 123–2026 end")] == [Kind.NUMBER]
