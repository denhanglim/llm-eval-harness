# tests/test_optimizer.py
import pytest
from unittest.mock import patch, MagicMock
from evals.optimizer import PromptOptimizer
from evals.schema import Score, ScoreType, RunOutput, FeedbackEntry, FeedbackRating


def _make_output(case_id, prompt_hash="abc"):
    return RunOutput(
        run_id="run-001", case_id=case_id, prompt_hash=prompt_hash,
        model="claude-haiku-4-5", output="output", input_tokens=10,
        output_tokens=5, cost_usd=0.0, created_at="2026-06-01T00:00:00Z"
    )


def _make_score(case_id, value):
    return Score(
        run_id="run-001", case_id=case_id,
        scorer_type=ScoreType.EXACT_MATCH, value=value
    )


def test_select_worst_cases():
    optimizer = PromptOptimizer.__new__(PromptOptimizer)
    outputs = [_make_output(f"tc-{i:03d}") for i in range(10)]
    scores = [_make_score(f"tc-{i:03d}", float(i) / 10) for i in range(10)]
    worst = optimizer._select_worst_cases(outputs, scores, n=3)
    assert len(worst) == 3
    # ascending order (worst first)
    assert worst[0][1].value <= worst[1][1].value


def test_recency_weighted_feedback_recent_wins():
    optimizer = PromptOptimizer.__new__(PromptOptimizer)
    old = FeedbackEntry(
        run_id="run-001", case_id="tc-001",
        rating=FeedbackRating.THUMBS_DOWN,
        created_at="2026-01-01T00:00:00+00:00"
    )
    recent = FeedbackEntry(
        run_id="run-001", case_id="tc-001",
        rating=FeedbackRating.THUMBS_UP,
        created_at="2026-06-01T00:00:00+00:00"
    )
    signal = optimizer._feedback_signal([old, recent])
    assert signal > 0  # recent positive outweighs old negative


def test_feedback_signal_empty_returns_zero():
    optimizer = PromptOptimizer.__new__(PromptOptimizer)
    assert optimizer._feedback_signal([]) == 0.0


def test_propose_calls_llm_and_returns_new_prompt():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Improved system prompt here.")]

    with patch("evals.optimizer.anthropic.Anthropic") as MockClient:
        MockClient.return_value.messages.create.return_value = mock_response
        optimizer = PromptOptimizer(optimizer_model="claude-sonnet-4-6")
        result = optimizer.propose(
            current_prompt="Original prompt.",
            worst_cases=[(_make_output("tc-001"), _make_score("tc-001", 0.2))],
            feedback_signal=0.5,
        )
        assert result == "Improved system prompt here."


def test_propose_raises_with_no_signal():
    optimizer = PromptOptimizer.__new__(PromptOptimizer)
    with pytest.raises(ValueError, match="no signal"):
        optimizer.propose(
            current_prompt="Original prompt.",
            worst_cases=[],
            feedback_signal=None,
        )
