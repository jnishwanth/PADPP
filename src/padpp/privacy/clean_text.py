"""The only kind of text the gateway accepts: text in which every personal value is hidden.

Only code in `privacy/` may make one. The key to its constructor is `_MINT`, which no other
file imports (a test reads every file to be sure, and for the tricks that skip a constructor:
`object.__new__`, `__class__` and `object.__setattr__`). The object is read-only. Its `originals`
(what was hidden, for the gateway's last scan of a prompt) never show in `repr`, `str`, JSON,
a pickle or a copy: whatever prints or saves a CleanText by mistake gets no personal value.
"""

import weakref
from collections.abc import Mapping
from types import MappingProxyType

from padpp.models import Kind

_MINT = object()
# Every CleanText the constructor has made. Python cannot stop code that goes out of its way
# (`object.__new__` and the slots give a working look-alike), so the gateway calls `is_genuine`
# and refuses anything that is not in here.
_MADE: "weakref.WeakSet[CleanText]" = weakref.WeakSet()


def is_genuine(thing: object) -> bool:
    """True only for a CleanText that this module's constructor made."""
    return type(thing) is CleanText and thing in _MADE


class CleanText:
    __slots__ = (
        "__weakref__",
        "_allowed",
        "_confirmed",
        "_originals",
        "_spellings",
        "_text",
        "_tokens",
    )

    def __init__(
        self,
        text: str,
        tokens: frozenset[str],
        allowed_numbers: frozenset[str],
        confirmed_public: bool,
        originals: Mapping[str, tuple[Kind, str]],
        spellings: Mapping[str, tuple[str, ...]] | None = None,
        *,
        _mint: object = None,
    ):
        if _mint is not _MINT:
            raise TypeError("only the cleaning code makes a CleanText")
        put = object.__setattr__
        put(self, "_text", text)
        put(self, "_tokens", frozenset(tokens))
        put(self, "_allowed", frozenset(allowed_numbers))
        put(self, "_confirmed", confirmed_public)
        put(self, "_originals", MappingProxyType(dict(originals)))
        put(
            self,
            "_spellings",
            MappingProxyType({token: tuple(each) for token, each in (spellings or {}).items()}),
        )
        _MADE.add(self)

    def __init_subclass__(cls, **kwargs):
        # A subclass could write its own constructor, which would need no key.
        raise TypeError("a CleanText cannot be subclassed")

    @property
    def text(self) -> str:
        return self._text

    @property
    def tokens(self) -> frozenset[str]:
        return self._tokens

    @property
    def allowed_numbers(self) -> frozenset[str]:
        """The digits of dates and amounts that are meant to be in the text, so that the
        gateway's scan does not block them as long numbers."""
        return self._allowed

    @property
    def confirmed_public(self) -> bool:
        return self._confirmed

    @property
    def originals(self) -> Mapping[str, tuple[Kind, str]]:
        """Token -> (kind, value). Only for the scan of a prompt. Never print or save it."""
        return self._originals

    @property
    def spellings(self) -> Mapping[str, tuple[str, ...]]:
        """Token -> every way the value was printed in the text, as it was printed. One person
        is "Murugan Selvaraj" and "MURUGAN SELVARAJ", and the gateway's last scan must look for
        both. Never print or save it."""
        return self._spellings

    def __setattr__(self, name, value):
        raise AttributeError("a CleanText cannot be changed")

    def __delattr__(self, name):
        raise AttributeError("a CleanText cannot be changed")

    def __repr__(self) -> str:
        return f"CleanText({len(self._text)} characters, {len(self._tokens)} tokens)"

    def __reduce_ex__(self, protocol):
        # Pickle and copy both come here. A copy of the originals in a file or a message is a leak.
        raise TypeError("a CleanText cannot be saved or copied")

    def __getstate__(self):
        # A serialiser that skips `__reduce_ex__` would ask for this, and the state holds the originals.
        raise TypeError("a CleanText cannot be saved or copied")
