"""A text, searched: what the finder found in exactly this text, and whether it was fully able to.

`clean` and `confirm_public` take a `Searched`, and nothing else, as their word that the text
was looked through. A caller cannot say "ready" or hand over a list of findings: only `search`
makes one, from the finder itself, and it remembers which text it searched. So findings from
another text, an empty list, or a literal `ready=True` are all refused.

Python cannot stop code that goes out of its way (`object.__new__`, importing the private key),
which is why `clean` also checks a private record of every `Searched` that `search` made, and a
test reads the source for the tricks.
"""

import hashlib
import weakref

from padpp.models import Finding
from padpp.privacy.neutralise import neutralise

_MINT = object()
_MADE: "weakref.WeakSet[Searched]" = weakref.WeakSet()


def digest(text: str) -> bytes:
    # Not `encode()` alone: a text with a lone surrogate (damaged OCR) must not raise a
    # message that quotes it.
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()


class Searched:
    __slots__ = ("__weakref__", "_digest", "_findings", "_ready")

    def __init__(
        self, text_digest: bytes, findings: tuple[Finding, ...], ready: bool, *, _mint=None
    ):
        if _mint is not _MINT:
            raise TypeError("only a search makes a Searched")
        object.__setattr__(self, "_digest", text_digest)
        object.__setattr__(self, "_findings", tuple(findings))
        object.__setattr__(self, "_ready", bool(ready))
        _MADE.add(self)

    def __init_subclass__(cls, **kwargs):
        raise TypeError("a Searched cannot be subclassed")

    @property
    def findings(self) -> tuple[Finding, ...]:
        return self._findings

    @property
    def ready(self) -> bool:
        """True only if every detector the service requires ran on this text."""
        return self._ready

    def __setattr__(self, name, value):
        raise AttributeError("a Searched cannot be changed")

    def __delattr__(self, name):
        raise AttributeError("a Searched cannot be changed")

    def __repr__(self) -> str:
        return f"Searched({len(self._findings)} findings, ready={self._ready})"

    def __reduce_ex__(self, protocol):
        raise TypeError("a Searched cannot be saved or copied")

    def __getstate__(self):
        raise TypeError("a Searched cannot be saved or copied")


def search(
    finder, text, language="en", known=(), allowed=frozenset(), offices_public=False
) -> Searched:
    """Run the finder on the text, neutralised, and keep what it found with the text's digest.
    `offices_public`: the document's type prints the address of the office that issued it."""
    text = neutralise(text)
    # Passed only when set, so a finder that predates it (a test's stand-in) still works.
    extra = {"offices_public": True} if offices_public else {}
    found = finder.find(text, language, known=list(known), allowed=allowed, **extra)
    return Searched(digest(text), tuple(found), finder.ready, _mint=_MINT)


def check(searched: object, text: str) -> Searched:
    """The Searched, if it is a real one and is about this text (neutralised, as `search` does).

    The errors say nothing about the text.
    """
    if type(searched) is not Searched or searched not in _MADE:
        raise TypeError("findings must come from a search")
    if searched._digest != digest(neutralise(text)):
        raise ValueError("these findings are for another text")
    return searched
