"""A handler's optional parts are named in one place (doctypes/base.HOOKS), with defaults in
`Handler`. The pipeline asks each one directly, so a hook spelt wrong would be a new attribute
that nothing reads, and its privacy step would be skipped without a word. These tests stop that."""

from difflib import SequenceMatcher

import pytest

from padpp.doctypes import HANDLERS, handlers_for
from padpp.doctypes.base import HOOKS, Handler, missing_hooks
from padpp.models import DocType
from tests.plugin import REPO


def _names(handler) -> set[str]:
    """Every public name a handler's own classes set, apart from what `Handler` and object give."""
    names = set()
    for cls in type(handler).__mro__:
        if cls in (Handler, object):
            continue
        names |= {name for name in vars(cls) if not name.startswith("_")}
    return names


@pytest.mark.parametrize("doc_type", list(HANDLERS), ids=str)
def test_every_handler_has_every_hook(doc_type):
    handler = HANDLERS[doc_type]
    assert isinstance(handler, Handler)
    assert missing_hooks(handler) == []


@pytest.mark.parametrize("doc_type", list(HANDLERS), ids=str)
def test_no_handler_sets_a_name_close_to_a_hook(doc_type):
    for name in _names(HANDLERS[doc_type]) - set(HOOKS):
        for hook in HOOKS:
            close = SequenceMatcher(None, name, hook).ratio()
            assert close < 0.8, f"{name!r} looks like the hook {hook!r}"


def test_the_close_name_check_would_catch_a_typo():
    class Misspelt(Handler):
        hidden_kind = None  # meant to be hidden_kinds

    assert any(
        SequenceMatcher(None, name, hook).ratio() >= 0.8
        for name in _names(Misspelt())
        for hook in HOOKS
    )


def test_a_handler_without_the_hooks_stops_the_service_at_start(monkeypatch):
    class Bare:
        doc_type = DocType.UNKNOWN

    monkeypatch.setitem(HANDLERS, DocType.UNKNOWN, Bare())
    with pytest.raises(TypeError, match="Bare lacks summarises"):
        handlers_for(REPO / "config")


def test_the_defaults_do_least():
    handler = Handler()
    assert handler.summarises is False
    assert handler.office_addresses_are_public is False
    assert handler.asked_when_missing == frozenset()
    assert handler.public_values("No: GO/12/2026 dated 07-10-2026") == frozenset()
    assert handler.hidden_kinds({}) == set()
    assert handler.not_charged({}) == frozenset()
