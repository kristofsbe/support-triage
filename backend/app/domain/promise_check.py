"""Deterministic check that a draft reply makes no price, date, refund or warranty promise (§6, gate 9)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.domain.text import fold, is_negated

_MONTHS = (
    r"(?:januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december"
    r"|janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre"
    r"|january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|okt|nov|dec)"
)
_WEEKDAYS = (
    r"(?:maandag|dinsdag|woensdag|donderdag|vrijdag|zaterdag|zondag"
    r"|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche"
    r"|monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
)

_CHECKS: list[tuple[str, re.Pattern[str], bool]] = [
    # (kind, pattern, negatable)
    ("price", re.compile(r"€\s?\d|\d[\d.,]*\s?(?:€|eur\b|euro)|\beur\s?\d"), False),
    (
        "price",
        re.compile(r"\b(?:kost|kosten|bedraagt|prijs\s+(?:is|van|bedraagt))\s+(?:\w+\s+){0,2}\d"),
        False,
    ),
    ("price", re.compile(r"\b(?:coute|coutera|prix\s+(?:est|de|sera))\s+(?:\w+\s+){0,2}\d"), False),
    ("price", re.compile(r"\b(?:costs?|will\s+cost|price\s+(?:is|of|will\s+be))\s+(?:\w+\s+){0,2}\d"), False),
    (
        "date",
        re.compile(r"\b\d{1,2}\s+" + _MONTHS + r"\b|\b" + _MONTHS + r"\s+\d{1,2}(?:st|nd|rd|th)?\b"),
        False,
    ),
    (
        "date",
        re.compile(r"\b(?!24/7\b|7/7\b)\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\b\d{1,2}[.-]\d{1,2}[.-]\d{2,4}\b"),
        False,
    ),
    (
        "date",
        re.compile(r"\b(?:op|ce|le|on|this|next|volgende|deze|aanstaande|prochain)\s+" + _WEEKDAYS + r"\b"),
        False,
    ),
    ("date", re.compile(r"\b(?:morgen|overmorgen|demain|apres-demain|tomorrow)\b"), False),
    ("date", re.compile(r"\b(?:om|a|at)\s+\d{1,2}(?:[:.h]\d{2}|\s?(?:u|uur|h|am|pm))\b"), False),
    (
        "refund",
        re.compile(
            r"\b(?:terugbetal\w*|terugstort\w*|creditnota\w*|korting\w*|rembours\w*|ristourne\w*"
            r"|reduction\w*|avoir\b|refund\w*|reimburs\w*|credit\s+note|discount\w*|compensation\w*|compensatie\w*)"
        ),
        True,
    ),
    (
        "warranty",
        re.compile(
            r"\b(?:valt|vallen)\s+(?:\w+\s+){0,3}onder\s+(?:de\s+)?garantie\b"
            r"|\b(?:pris|prise)\s+en\s+charge\s+(?:\w+\s+){0,2}garantie\b|\bcouvert\w*\s+par\s+(?:la\s+)?garantie\b"
            r"|\bcovered\s+(?:\w+\s+){0,2}warranty\b|\bunder\s+warranty\b"
            r"|\b(?:gratis|kosteloos|gratuit\w*|free\s+of\s+charge|at\s+no\s+cost)\b"
        ),
        True,
    ),
]


@dataclass(frozen=True)
class PromiseCheck:
    passed: bool
    violations: list[tuple[str, str]] = field(default_factory=list)  # (kind, matched text)


def check_promises(reply: str) -> PromiseCheck:
    folded = fold(reply)
    violations: list[tuple[str, str]] = []
    for kind, pattern, negatable in _CHECKS:
        for m in pattern.finditer(folded):
            if negatable and is_negated(folded, m.start(), m.end(), window=5):
                continue
            violations.append((kind, m.group(0)))
    return PromiseCheck(not violations, violations)


_AI_MENTION = re.compile(
    r"\b(?:ai|a\.i\.|kunstmatige\s+intelligentie|intelligence\s+artificielle|artificial\s+intelligence"
    r"|language\s+model|taalmodel|modele\s+de\s+langage|chatbot|llm|claude|gpt|ia)\b"
    r"|\bals\s+(?:een\s+)?(?:ai|assistent)\b|\bas\s+an\s+(?:ai|assistant)\b|\ben\s+tant\s+qu.(?:ia|assistant)\b"
)


def mentions_ai(reply: str) -> bool:
    return bool(_AI_MENTION.search(fold(reply)))
