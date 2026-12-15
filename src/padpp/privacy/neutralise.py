"""Swap the angle brackets of a document, so that it cannot print a token of ours."""

# Look-alikes that stand in for the angle brackets. The same length, so a finding's start and
# end stay true.
_SWAP = str.maketrans({"<": "‹", ">": "›"})


def neutralise(text: str) -> str:
    """Swap `<` and `>` for `‹` and `›`. A document that prints `<AADHAAR_1>` would otherwise
    look as if our own cleaning had been there, and a reader of the cleaned text could not tell."""
    return text.translate(_SWAP)
