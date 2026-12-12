"""Abuse filter for custom text (monograms, messages).

A first gate only: every customised order also goes through the atelier's design review
(CP-8). Matching is on whole words after normalisation, never on substrings, so names like
"Scunthorpe" or "Dickens" are not refused; letters spaced out to dodge the list ("F U C K",
"f.u.c.k") are joined back together first.
"""

import re
import unicodedata
from typing import Final

from commerce_api.domain.moderation_terms import BLOCKED_TERMS

_LEET: Final = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"}
)
_WORD: Final = re.compile(r"[a-z]+")
# Runs of single letters separated by spaces or punctuation: "f u c k", "f.u.c.k".
_SPACED: Final = re.compile(r"\b(?:[a-z][\s.\-_*]+){2,}[a-z]\b")


def _normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return folded.lower().translate(_LEET)


def _squeeze(word: str) -> str:
    """`fuuuck` → `fuck`: repeated letters collapsed, as people stretch words to dodge lists."""
    return re.sub(r"(.)\1+", r"\1", word)


def is_blocked(text: str, extra: frozenset[str] = frozenset()) -> bool:
    """`extra`: the store's own additions (settings); the built-in list always applies."""
    normalised = _normalise(text)
    joined = _SPACED.sub(lambda match: re.sub(r"[^a-z]", "", match.group(0)), normalised)
    for word in _WORD.findall(joined):
        for form in (word, _squeeze(word)):
            if form in BLOCKED_TERMS or form in extra:
                return True
    return False
