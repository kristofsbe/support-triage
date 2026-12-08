"""Eval setups: the rules baseline the models must beat, the default with and without the Jev gate, and a
cheap all-Haiku variant."""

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
    use_jev: bool = False


SETUPS: dict[str, Setup] = {
    s.name: s
    for s in [
        Setup("default", "Haiku classify + Sonnet reply; gate 4 on self-reported confidence", HAIKU, SONNET),
        Setup(
            "default-jev",
            "Haiku classify + Sonnet reply; gate 4 on Jev's probability that the category is right",
            HAIKU,
            SONNET,
            use_jev=True,
        ),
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
