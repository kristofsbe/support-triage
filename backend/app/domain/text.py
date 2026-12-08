"""Small text helpers shared by the deterministic rules."""

from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")

NEGATIONS = frozenset(
    {
        # nl
        "geen",
        "niet",
        "nie",
        "nooit",
        "zonder",
        "noch",
        # fr
        "pas",
        "aucun",
        "aucune",
        "sans",
        "jamais",
        "ni",
        "plus",
        # en
        "no",
        "not",
        "never",
        "without",
        "nor",
        "dont",
        "doesnt",
        "isnt",
        "cant",
        "cannot",
        "wont",
        "didnt",
    }
)


def fold(text: str) -> str:
    """Lower-case, strip accents, normalise apostrophes and whitespace. Idempotent."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = t.replace("’", "'").replace("‘", "'").replace("`", "'")
    t = t.casefold()
    # casefold can produce new combining marks for a few code points; strip again
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return _WS.sub(" ", t).strip()


_TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.replace("'", ""))


def is_negated(folded: str, start: int, end: int, window: int = 4) -> bool:
    """True if one of the `window` tokens before the match, or a token inside it, is a negation."""
    before = tokens(folded[:start])[-window:]
    inside = tokens(folded[start:end])
    # French "n'y a pas", "ne ... pas": the "pas" usually sits inside or right before the match
    return any(t in NEGATIONS for t in before + inside)
