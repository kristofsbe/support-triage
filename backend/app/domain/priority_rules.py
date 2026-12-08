"""Deterministic priority floor rules applied on top of the model's priority (§2).

- safety → urgent
- breakdown + "no heating" in Nov–Mar → at least high
- breakdown for a vulnerable contact → urgent
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from app.domain.models import Category, Priority, max_priority
from app.domain.text import fold

WINTER_MONTHS = frozenset({11, 12, 1, 2, 3})

_NO_HEAT = re.compile(
    r"\bgeen\s+(?:\w+\s+)?(?:verwarming|warmte|chauffage)\b"
    r"|\b(?:verwarming|warmtepomp|ketel|cv)\s+(?:\w+\s+){0,3}(?:doet\s+het\s+niet|doet\s+niks|werkt\s+niet|werkt\s+nie|valt\s+uit|uitgevallen|stuk|kapot)"
    r"|\b(?:ijs)?koud\s+(?:in\s+)?(?:huis|het\s+huis|de\s+woning|binnen)\b|\bhet\s+is\s+(?:hier\s+)?(?:ijs)?koud\b"
    r"|\b(?:pas|plus|aucun)\s+de\s+chauffage\b|\bsans\s+chauffage\b"
    r"|\bchauffage\s+(?:\w+\s+){0,3}(?:ne\s+fonctionne|ne\s+marche|en\s+panne|ne\s+chauffe|est\s+coupe|hors\s+service)"
    r"|\b(?:pompe\s+a\s+chaleur|chaudiere)\s+(?:\w+\s+){0,3}(?:en\s+panne|ne\s+(?:fonctionne|marche|demarre|chauffe))"
    r"|\bil\s+fait\s+(?:tres\s+)?froid\b|\bon\s+gele\b|\bgele\b"
    r"|\bno\s+(?:\w+\s+)?heat(?:ing)?\b|\bheating\s+(?:\w+\s+){0,3}(?:not\s+working|stopped|broken|down|off|failed|died)"
    r"|\b(?:heat\s+pump|boiler)\s+(?:\w+\s+){0,3}(?:not\s+working|stopped|broken|failed|died|is\s+down)"
    r"|\bfreezing\b|\b(?:house|home|flat|apartment)\s+is\s+(?:\w+\s+)?cold\b"
)


def mentions_no_heating(text: str) -> bool:
    return bool(_NO_HEAT.search(fold(text)))


@dataclass(frozen=True)
class PriorityResult:
    priority: Priority
    reasons: list[str] = field(default_factory=list)


def apply_priority_rules(
    *,
    model_priority: Priority,
    category: Category,
    safety: bool,
    text: str,
    received_at: datetime,
    vulnerable: bool,
) -> PriorityResult:
    p = model_priority
    reasons: list[str] = []
    if safety or category == Category.safety:
        if p != Priority.urgent:
            reasons.append("safety_urgent")
        return PriorityResult(Priority.urgent, reasons)
    if category == Category.breakdown:
        if vulnerable:
            if p != Priority.urgent:
                reasons.append("vulnerable_breakdown_urgent")
            return PriorityResult(Priority.urgent, reasons)
        if received_at.month in WINTER_MONTHS and mentions_no_heating(text):
            raised = max_priority(p, Priority.high)
            if raised != p:
                reasons.append("winter_no_heating_high")
            p = raised
    return PriorityResult(p, reasons)
