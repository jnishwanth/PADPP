"""Turns text into a CleanText: every found value becomes a token, a mask or nothing.

What each kind becomes is `llm:` in config/redaction.yaml. Two things here are not options:
`<` and `>` in the document are swapped first, so the document cannot print a token of its own,
and nothing is cleaned unless the finder itself says every detector was running (a `Searched`,
made by `search` from this very text), because text that was only partly searched is not clean.
"""

from padpp.models import Finding, Sensitivity
from padpp.privacy.clean_text import _MINT, CleanText
from padpp.privacy.neutralise import neutralise
from padpp.privacy.redaction import RedactionRules
from padpp.privacy.searched import Searched, check
from padpp.privacy.tokens import TokenBook

# What goes between two spans of one text.
JOIN = "\n"


class NotPublic(Exception):
    """Something was found in a text that was to be sent as it is. The message says nothing of it."""


class DetectionUnavailable(Exception):
    """A detector is missing, so the text was not fully searched. Nothing is made from it."""


def clean(
    text: str,
    searched: Searched,
    book: TokenBook,
    rules: RedactionRules,
    sensitivity: Sensitivity,
    allowed: frozenset[str],
    spans: list[tuple[int, int]] | None = None,
) -> CleanText:
    """The text with each finding replaced as `rules` says for an LLM at this sensitivity.

    `searched` is what `search` made from this very text: it holds the findings and whether
    every detector ran, and when that is False nothing is made. `spans` keeps only those parts of
    the text; a part that cuts a finding grows to hold the whole of it.
    """
    check(searched, text)
    if not searched.ready:
        raise DetectionUnavailable
    text = neutralise(text)
    found = _in_order(text, list(searched.findings))
    hidden = []  # (finding, what is shown, token or None)
    spellings: dict[str, list[str]] = {}
    for finding in found:
        kind, value = finding.kind, text[finding.start : finding.end]
        token = book.token_for(kind, value)
        if value not in spellings.setdefault(token, []):
            spellings[token].append(value)
        how = rules.rule(kind, sensitivity).llm
        shown = {"token": token, "mask": rules.mask(kind, value), "remove": ""}[how]
        hidden.append((finding, shown, token if how == "token" else None))

    # Every value the book holds, not only those found in this text: a value the rules read
    # that no detector found here is still one the gateway's last scan must look for.
    # Asked once: the book makes a new table each time.
    originals = book.originals()
    tokens: set[str] = set()
    parts = []
    for start, end in _windows(len(text), found, spans):
        parts.append(_render(text, start, end, hidden, tokens))
    return CleanText(
        JOIN.join(parts),
        frozenset(tokens),
        frozenset(allowed),
        False,
        originals,
        {token: tuple(each) for token, each in spellings.items()},
        _mint=_MINT,
    )


def confirm_public(text: str, searched: Searched) -> CleanText:
    """A text with nothing in it to hide may go out as it is. Anything found says it is not public."""
    check(searched, text)
    if not searched.ready:
        raise DetectionUnavailable
    if searched.findings:
        raise NotPublic
    return CleanText(neutralise(text), frozenset(), frozenset(), True, {}, _mint=_MINT)


def _in_order(text: str, findings: list[Finding]) -> list[Finding]:
    found = sorted(findings, key=lambda f: (f.start, f.end))
    previous = 0
    for finding in found:
        # The message names the problem, never a value from the text.
        if not 0 <= finding.start < finding.end <= len(text):
            raise ValueError("a finding lies outside the text")
        if finding.start < previous:
            raise ValueError("findings overlap")
        previous = finding.end
    return found


def _windows(length: int, found: list[Finding], spans: list[tuple[int, int]] | None):
    """The parts of the text to keep, in order, joined where they overlap or touch."""
    if spans is None:
        return [(0, length)]
    windows: list[list[int]] = []
    for start, end in sorted((max(a, 0), min(b, length)) for a, b in spans):
        if start >= end:
            continue
        # A cut through a value would leave part of it showing.
        for finding in found:
            if finding.start < end and start < finding.end:
                start, end = min(start, finding.start), max(end, finding.end)
        if windows and start <= windows[-1][1]:
            windows[-1][1] = max(windows[-1][1], end)
        else:
            windows.append([start, end])
    # Growing a window may have made it meet the next.
    merged: list[list[int]] = []
    for start, end in windows:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def _render(text, start, end, hidden, tokens: set[str]) -> str:
    out, at = [], start
    for finding, shown, token in hidden:
        if finding.end <= start or finding.start >= end:
            continue
        out += [text[at : finding.start], shown]
        at = finding.end
        if token:
            tokens.add(token)
    out.append(text[at:end])
    return "".join(out)
