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


_CLAUSE_BREAK = re.compile(r"[,.;:!?\n()]|\s(?:mais|maar|but|et|en|and|or|of|ou|toch|however|pourtant)\s")


def is_negated(folded: str, start: int, end: int, window: int = 4) -> bool:
    """True if a negation word sits in the same clause just before the match, or inside the match.

    The look-back stops at clause punctuation and at conjunctions ("pas de chauffage et fuite de gaz" is
    not a negated gas leak). French "plus" only negates after "ne"/"n'" ("en plus, ça sent le gaz" is not).
    """
    before_text = folded[:start]
    breaks = list(_CLAUSE_BREAK.finditer(before_text))
    if breaks:
        before_text = before_text[breaks[-1].end() :]
    before = tokens(before_text)[-window:]
    inside = tokens(folded[start:end])
    if any(t in NEGATIONS for t in before + inside):
        return True
    # French "ne … plus" / "n'y a plus": "plus" negates only together with "ne"/"n'" in the same clause
    scope = before + inside
    return "plus" in scope and any(t in ("ne", "n", "ny") for t in before + inside[:2])
