"""One spelling for the marks that sit between the parts of an ID.

PDF text often holds an en dash, a Unicode hyphen or a soft hyphen where "-" was meant, and
invisible characters (a zero-width space) where nothing shows. Each check that looks for an ID
reads the text through this first, so "4821–7736–1094" is "4821-7736-1094" to all of them.
"""

import unicodedata

# Dashes that are not in Unicode's dash group (Pd): the minus sign, and the soft hyphen, which
# is an invisible character (Cf) but marks a break that a PDF shows as "-".
_ALSO_DASHES = {"−", "­"}


def plain_separators(text: str, keep_length: bool = False) -> str:
    """Every dash or hyphen becomes "-", and every invisible character is dropped.

    With `keep_length`, an invisible character becomes "-" instead, so that a position in the
    result is the same position in the text (the detectors report where a value is).
    """
    out = []
    for char in text:
        group = unicodedata.category(char)
        if group == "Pd" or char in _ALSO_DASHES:
            out.append("-")
        elif group == "Cf":
            if keep_length:
                out.append("-")
        else:
            out.append(char)
    return "".join(out)
