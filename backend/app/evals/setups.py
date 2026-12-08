"""Eval setups (§10): the rules baseline the models must beat, the production default and a cheap variant."""

from __future__ import annotations

from dataclasses import dataclass

HAIKU = "anthropic:claude-haiku-5-5"
SONNET = "anthropic:claude-sonnet-5-5"


@dataclass(frozen=True)
class Setup:
    name: str
    description: str
    classify: str
    reply: str
    rules_only: bool = False


SETUPS: dict[str, Setup] = {
    s.name: s
    for s in [
        Setup("default", "Haiku classify + Sonnet reply (production default)", HAIKU, SONNET),
        Setup("haiku", "Haiku for classify and reply (cheaper)", HAIKU, HAIKU),
        Setup(
            "rules",
            "Keyword rules only (no LLM): the baseline to beat; nothing can be auto-sent without a draft",
            "rules",
            "none",
            rules_only=True,
        ),
    ]
}
