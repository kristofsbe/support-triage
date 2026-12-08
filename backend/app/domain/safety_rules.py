"""Deterministic safety rules (BR5). Either these rules or the model can flag safety; never auto-reply.

Patterns run on accent-folded, lower-cased text, so they are case- and accent-insensitive.
A match is ignored when it is negated ("geen gaslucht", "pas d'odeur de gaz", "no gas smell").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from app.domain.text import fold, is_negated

SafetyKind = Literal["gas", "co", "smoke", "sparks", "water_electrics"]

_W = r"(?:[a-z0-9']+\s+)"  # one word + space

_RULES: list[tuple[SafetyKind, str, re.Pattern[str]]] = [
    # --- gas smell / leak
    ("gas", "nl", re.compile(r"\bgas\s?(?:lucht|geur|lek|reuk)\w*")),
    (
        "gas",
        "nl",
        re.compile(
            r"\b(?:ruik|ruiken|rieken|riekt|ruikt|stinkt|stinken|meurt|meur|smelt)\s+"
            + _W
            + r"{0,7}(?:naar\s+)?gas\b"
        ),
    ),
    ("gas", "nl", re.compile(r"\bgas\s+" + _W + r"{0,2}(?:ruiken|rieken|ruik)\b")),
    ("gas", "fr", re.compile(r"\b(?:odeur|odeurs|relent)\s+(?:de\s+|d')?" + _W + r"{0,2}gaz\b")),
    ("gas", "fr", re.compile(r"\b(?:sent|sens|sentir|sentons|sentait)\s+" + _W + r"{0,6}gaz\b")),
    ("gas", "fr", re.compile(r"\bfuite\s+(?:de\s+)?gaz\b")),
    ("gas", "en", re.compile(r"\bgas\s+(?:smell|leak|odou?r)\w*")),
    ("gas", "en", re.compile(r"\bsmell\w*\s+" + _W + r"{0,6}(?:of|like)\s+(?:\w+\s+)?gas\b")),
    ("gas", "en", re.compile(r"\bsmell\w*\s+gas\b")),
    # --- carbon monoxide
    ("co", "nl", re.compile(r"\bkoolmonoxide\w*|\bco[\s-]?(?:alarm|melder|detector|meter)\w*")),
    ("co", "fr", re.compile(r"\bmonoxyde\b|\b(?:detecteur|alarme|detecteurs)\s+(?:de\s+|d')?co\b")),
    ("co", "en", re.compile(r"\bcarbon\s+monoxide\b|\bco\s+(?:alarm|detector)s?\b")),
    ("co", "any", re.compile(r"\ba01\b")),
    # --- smoke
    ("smoke", "nl", re.compile(r"\brook(?:t|ontwikkeling|wolk|pluim)?\b|\brookt\b|\bwalm\w*")),
    ("smoke", "fr", re.compile(r"\bfumee\w*|\bfume\b")),
    ("smoke", "en", re.compile(r"\bsmok(?:e|ing|ey|y)\b")),
    # --- sparks / burning
    (
        "sparks",
        "nl",
        re.compile(r"\bvonk\w*|\bbrand\s?(?:geur|lucht)\w*|\bschroei\w*|\bsmeul\w*|\bkortsluiting\b"),
    ),
    (
        "sparks",
        "fr",
        re.compile(
            r"\betincelle\w*|\b(?:odeur\s+de|sent\s+le)\s+brule\b|\bcourt[\s-]circuit\b|\bgrésill\w*|\bgresill\w*"
        ),
    ),
    (
        "sparks",
        "en",
        re.compile(
            r"\bspark(?:s|ing|ed)?\b|\bburning\s+smell\b|\bsmell\w*\s+(?:of\s+)?burning\b|\bscorch\w*|\bshort[\s-]circuit\w*"
        ),
    ),
]

_WATER = re.compile(
    r"\b(?:lek|lekt|lekken|lekkage|druppel\w*|fuite|fuit|goutte\w*|inond\w*|leak\w*|drip\w*|flood\w*)\b"
    r"|\bwater\s+(?:\w+\s+)?(?:op|onder|bij|in|on|under|near|into|around|over)\b"
    r"|\beau\s+(?:\w+\s+)?(?:sur|sous|pres|dans|autour)\b"
)
_ELECTRIC = re.compile(
    r"\b(?:stopcontact\w*|elektri\w*|electri\w*|zekering\w*|bekabeling|bedrading|draden|prise\w*|tableau\s+electrique"
    r"|disjoncteur\w*|cable\w*|socket\w*|wiring|fuse\s?box|fusebox|plug\w*|power\s+outlet|outlet)\b"
)

# Smoke words that are about smoke *detectors* or chimney maintenance, not actual smoke.
_SMOKE_BENIGN = re.compile(
    r"\brook(?:melder|detector)\w*|\bdetecteur\w*\s+de\s+fumee\b|\bsmoke\s+(?:alarm|detector)s?\b"
)


@dataclass(frozen=True)
class SafetyMatch:
    kind: SafetyKind
    lang: str
    term: str
    negated: bool = False


@dataclass(frozen=True)
class SafetyResult:
    triggered: bool
    matches: list[SafetyMatch] = field(default_factory=list)

    @property
    def kinds(self) -> list[str]:
        return sorted({m.kind for m in self.matches if not m.negated})


def check_safety(text: str) -> SafetyResult:
    folded = fold(text)
    matches: list[SafetyMatch] = []
    benign_spans = [m.span() for m in _SMOKE_BENIGN.finditer(folded)]
    for kind, lang, pattern in _RULES:
        for m in pattern.finditer(folded):
            if kind == "smoke" and any(s <= m.start() < e for s, e in benign_spans):
                continue
            neg = is_negated(folded, m.start(), m.end())
            matches.append(SafetyMatch(kind, lang, m.group(0), neg))
    # water near electrics: a water word and an electrical word within ~60 characters. Keep looking after a
    # negated pair ("geen lekkage bij het stopcontact, maar water druppelt op de zekeringkast").
    for w in _WATER.finditer(folded):
        lo, hi = max(0, w.start() - 60), min(len(folded), w.end() + 60)
        found = False
        for e in _ELECTRIC.finditer(folded, lo, hi):
            s, t = min(w.start(), e.start()), max(w.end(), e.end())
            neg = is_negated(folded, s, t, window=3)
            matches.append(SafetyMatch("water_electrics", "any", folded[s:t], neg))
            if not neg:
                found = True
                break
        if found:
            break
    triggered = any(not m.negated for m in matches)
    return SafetyResult(triggered, matches)
