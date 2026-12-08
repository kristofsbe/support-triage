"""Eval setups (§10). Model ids are PydanticAI-style '<provider>:<model>'."""

from __future__ import annotations

from dataclasses import dataclass

HAIKU = "anthropic:claude-haiku-5-5"
SONNET = "anthropic:claude-sonnet-5-5"
OR_OPENAI = "openrouter:openai/gpt-6.1-terra"
OR_GEMINI = "openrouter:google/gemini-4-hydrogen"


@dataclass(frozen=True)
class Setup:
    name: str
    description: str
    classify: str
    reply: str
    rules_only: bool = False
    needs_openrouter: bool = False


SETUPS: dict[str, Setup] = {
    s.name: s
    for s in [
        Setup("default", "Haiku classify + Sonnet reply (production default)", HAIKU, SONNET),
        Setup("sonnet", "Sonnet for classify and reply", SONNET, SONNET),
        Setup("haiku", "Haiku for classify and reply", HAIKU, HAIKU),
        Setup(
            "openrouter-openai",
            "OpenAI (via OpenRouter) classify + Sonnet reply",
            OR_OPENAI,
            SONNET,
            needs_openrouter=True,
        ),
        Setup(
            "openrouter-gemini",
            "Gemini (via OpenRouter) classify + Sonnet reply",
            OR_GEMINI,
            SONNET,
            needs_openrouter=True,
        ),
        Setup(
            "rules",
            "Keyword rules only (no LLM): baseline to beat; nothing can be auto-sent without a draft",
            "rules",
            "none",
            rules_only=True,
        ),
    ]
}
