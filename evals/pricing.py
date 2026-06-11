# evals/pricing.py
"""Model pricing — USD per million tokens.

Extend or override via the EVAL_PRICING_JSON environment variable:
    EVAL_PRICING_JSON='{"my-model": [2.5, 10.0]}'
Values are [input $/MTok, output $/MTok].
"""
from __future__ import annotations

import json
import os

# Anthropic list prices, cached 2026-06.
PRICING_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-fable-5":    (10.0, 50.0),
    "claude-opus-4-8":   (5.0, 25.0),
    "claude-opus-4-7":   (5.0, 25.0),
    "claude-opus-4-6":   (5.0, 25.0),
    "claude-opus-4-5":   (5.0, 25.0),
    "claude-sonnet-4-6": (3.0, 15.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "claude-haiku-4-5":  (1.0, 5.0),
}

# Unknown Anthropic model: assume Opus tier so estimates err on the high side.
_FALLBACK = (5.0, 25.0)


def _table() -> dict[str, tuple[float, float]]:
    table = dict(PRICING_PER_MTOK)
    raw = os.getenv("EVAL_PRICING_JSON")
    if raw:
        try:
            for model, pair in json.loads(raw).items():
                table[model] = (float(pair[0]), float(pair[1]))
        except (ValueError, TypeError, IndexError, AttributeError):
            pass  # malformed override should not crash a run
    return table


def price_per_mtok(model: str) -> tuple[float, float]:
    table = _table()
    if model in table:
        return table[model]
    # Prefix match covers date-suffixed variants, e.g. claude-haiku-4-5-20251001.
    for key, pair in table.items():
        if model.startswith(key):
            return pair
    return _FALLBACK


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    in_mtok, out_mtok = price_per_mtok(model)
    return (input_tokens * in_mtok + output_tokens * out_mtok) / 1_000_000
