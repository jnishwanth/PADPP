"""Hides what is inside one written value, and keeps the rest of its words.

A deed's boundary reads "Plot No. 31-H belonging to Thiru. S. Manimaran": its wording is worth
showing and a name and a number inside it are not. The finder searches the value on its own
(a value that wraps over two lines is one line there, so a name is not cut in two), and each
finding becomes what `output:` says in config/redaction.yaml for its kind: a token, a mask or
nothing. The tokens come from the document's own book, so the same person has the same token
here as everywhere else.

This is for what a viewer sees. What an LLM is given is made by `clean`, which refuses a text
that was only partly searched. Here a partly searched value still gives its best reading, and the
caller marks the field for review.
"""

from padpp.models import Sensitivity
from padpp.privacy.neutralise import neutralise
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.searched import Searched, check
from padpp.privacy.tokens import TokenBook


def hide_inside(
    value: str, searched: Searched, book: TokenBook, rules: RedactionRules, level: Sensitivity
) -> str:
    """The value with each personal value inside it hidden. `searched` is what `search` made
    from this very value."""
    check(searched, value)
    text = neutralise(value)
    shown, at = [], 0
    for finding in sorted(searched.findings, key=lambda f: f.start):
        original = text[finding.start : finding.end]
        how = rules.rule(finding.kind, level).output
        shown.append(text[at : finding.start])
        if how == "token":
            shown.append(book.token_for(finding.kind, original))
        elif how == "mask":
            shown.append(rules.mask(finding.kind, original))
        at = finding.end
    shown.append(text[at:])
    return " ".join("".join(shown).split())
