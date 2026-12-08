"""Model prices in USD per million tokens (Anthropic's published table, checked 2026-12-08).

genai-prices (bundled with PydanticAI) lists Haiku 5.5 at its >100K-token tier, so we keep our own table.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float
    cache_write: float


PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125),
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_read=0.10, cache_write=2.50),
    "claude-opus-5-5": Price(input=4.00, output=20.00, cache_read=0.20, cache_write=5.00),
    # TypeSafe Jev (decision model): input tokens only (genai-prices, 2026-12-08)
    "jev": Price(input=0.042, output=0.0, cache_read=0.0, cache_write=0.0),
}

USD_TO_EUR = 0.92


def model_key(model: str) -> str:
    """'anthropic:claude-haiku-5-5' -> 'claude-haiku-5-5'."""
    return model.split(":", 1)[1] if ":" in model else model


def cost_usd(
    model: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0
) -> float:
    key = model_key(model)
    p = PRICES.get("jev" if key.startswith("jev") else key)
    if p is None:
        return 0.0
    uncached = max(input_tokens - cache_read - cache_write, 0)
    return (
        uncached * p.input
        + cache_read * p.cache_read
        + cache_write * p.cache_write
        + output_tokens * p.output
    ) / 1_000_000
