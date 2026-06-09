# tests/test_runners.py
import pytest
from unittest.mock import patch, MagicMock
from evals.runners.anthropic import AnthropicRunner
from evals.runners.ollama import OllamaRunner


def test_anthropic_runner_returns_tuple():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="test output")]
    mock_response.usage.input_tokens = 10
    mock_response.usage.output_tokens = 5

    with patch("evals.runners.anthropic.anthropic.Anthropic") as MockClient:
        instance = MockClient.return_value
        instance.messages.create.return_value = mock_response
        runner = AnthropicRunner(model="claude-haiku-4-5", api_key="test")
        output, in_tok, out_tok = runner.complete("sys", "user msg")
        assert output == "test output"
        assert in_tok == 10
        assert out_tok == 5


def test_anthropic_runner_cost_calculation():
    runner = AnthropicRunner.__new__(AnthropicRunner)
    runner.model = "claude-haiku-4-5"
    # haiku: $1/MTok input, $5/MTok output → 1M+1M = $6
    cost = runner.estimate_cost(1_000_000, 1_000_000)
    assert abs(cost - 6.0) < 0.01


def test_ollama_runner_completes(httpx_mock):
    httpx_mock.add_response(
        method="POST",
        url="http://localhost:11434/api/chat",
        json={
            "message": {"content": "local output"},
            "prompt_eval_count": 20,
            "eval_count": 10
        }
    )
    runner = OllamaRunner(model="llama3", base_url="http://localhost:11434")
    output, in_tok, out_tok = runner.complete("sys", "user msg")
    assert output == "local output"
    assert in_tok == 20
    assert out_tok == 10


def test_ollama_cost_is_zero():
    runner = OllamaRunner.__new__(OllamaRunner)
    assert runner.estimate_cost(1_000_000, 1_000_000) == 0.0


def test_runner_protocol_has_required_methods():
    runner = AnthropicRunner.__new__(AnthropicRunner)
    assert hasattr(runner, "complete")
    assert hasattr(runner, "estimate_cost")
    assert hasattr(runner, "model")
