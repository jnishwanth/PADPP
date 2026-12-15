"""An LLM's answer is kept only if it can be found in the text the LLM was given.

This stops invented values: a tariff that is not on the bill, or a token such as <PERSON_7>
that the cleaning never made (an LLM that names one could make the service show a real person's
name in the wrong place when tokens are swapped back).
"""

import re
import unicodedata

from padpp.privacy.clean_text import CleanText

# The shape of our tokens, in any case. A document cannot print one: its own angle brackets
# were swapped. "<person_1>" is not <PERSON_1>, and is refused rather than read as it.
_TOKEN = re.compile(r"<[A-Za-z][A-Za-z_]*_\d+>")


def is_grounded(answer: str, text: CleanText) -> bool:
    """True if the answer is in the text, ignoring case and spacing, and every token in it is
    one the cleaning made."""
    # Full-width brackets and the like become plain ones first, so they cannot hide a token.
    if any(token not in text.tokens for token in _TOKEN.findall(_normal(answer))):
        return False
    wanted = _plain(answer)
    return bool(wanted) and wanted in _plain(text.text)


def _normal(words: str) -> str:
    return unicodedata.normalize("NFKC", words)


def _plain(words: str) -> str:
    return "".join(_normal(words).casefold().split())
