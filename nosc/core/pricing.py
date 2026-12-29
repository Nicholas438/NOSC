"""Groq on-demand prices in USD per 1 million tokens.

Rates taken from Groq model cards on 2026-12-30:
- openai/gpt-oss-120b: $0.33 input / $0.71 output
- openai/gpt-oss-20b: $0.17 input / $0.36 output
"""

from __future__ import annotations

PRICE_TABLE_USD_PER_MILLION: dict[str, dict[str, float]] = {
    "openai/gpt-oss-120b": {"input": 0.33, "output": 0.71},
    "openai/gpt-oss-20b": {"input": 0.17, "output": 0.36},
}

PRICE_TABLE_AS_OF = "2026-12-30"


def estimate_cost_usd(
    model: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
) -> float | None:
    if prompt_tokens is None or completion_tokens is None:
        return None
    rates = PRICE_TABLE_USD_PER_MILLION.get(model)
    if rates is None:
        return None
    cost = (prompt_tokens / 1_000_000) * rates["input"] + (
        completion_tokens / 1_000_000
    ) * rates["output"]
    return round(cost, 8)
