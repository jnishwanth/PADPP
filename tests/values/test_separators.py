"""Every dash is a plain hyphen and invisible characters are gone, before IDs are looked for.

PDF text often holds an en dash, a Unicode hyphen or a soft hyphen where a person typed "-",
and a zero-width space where nothing shows. An ID written with them must still be found.
"""

import pytest

from padpp.values.separators import plain_separators

DASHES = [
    "‐",  # hyphen
    "‑",  # non-breaking hyphen
    "‒",  # figure dash
    "–",  # en dash
    "—",  # em dash
    "―",  # horizontal bar
    "−",  # minus sign
    "­",  # soft hyphen
    "﹣",  # small hyphen-minus
    "－",  # full-width hyphen-minus
]


@pytest.mark.parametrize("dash", DASHES)
def test_every_dash_becomes_a_plain_hyphen(dash):
    assert plain_separators(f"4821{dash}7736") == "4821-7736"


def test_invisible_characters_are_dropped():
    assert plain_separators("4821\u200b7736﻿1094⁠") == "482177361094"


def test_with_keep_length_an_invisible_character_becomes_a_hyphen_so_positions_hold():
    text = "4821\u200b7736–1094"
    folded = plain_separators(text, keep_length=True)
    assert folded == "4821-7736-1094" and len(folded) == len(text)


def test_everything_else_stays():
    words = "Murugan Selvaraj, ₹1,905.60 — no"
    assert plain_separators(words.replace("—", "-")) == words.replace("—", "-")
