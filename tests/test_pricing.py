# tests/test_pricing.py
import pytest

from evals.pricing import cost_usd, price_per_mtok


def test_known_models():
    assert price_per_mtok("claude-haiku-4-5") == (1.0, 5.0)
    assert price_per_mtok("claude-sonnet-4-6") == (3.0, 15.0)
    assert price_per_mtok("claude-opus-4-8") == (5.0, 25.0)
    assert price_per_mtok("claude-fable-5") == (10.0, 50.0)


def test_prefix_match_for_dated_variants():
    assert price_per_mtok("claude-haiku-4-5-20251001") == (1.0, 5.0)


def test_unknown_model_falls_back_to_opus_tier():
    assert price_per_mtok("claude-something-new") == (5.0, 25.0)


def test_cost_usd_math():
    # 1M in + 1M out on sonnet 4.6 = 3 + 15
    assert abs(cost_usd("claude-sonnet-4-6", 1_000_000, 1_000_000) - 18.0) < 1e-9
    assert cost_usd("claude-haiku-4-5", 0, 0) == 0.0


def test_env_override(monkeypatch):
    monkeypatch.setenv("EVAL_PRICING_JSON", '{"my-model": [2.5, 10.0]}')
    assert price_per_mtok("my-model") == (2.5, 10.0)


def test_malformed_env_override_ignored(monkeypatch):
    monkeypatch.setenv("EVAL_PRICING_JSON", "not json")
    assert price_per_mtok("claude-haiku-4-5") == (1.0, 5.0)
