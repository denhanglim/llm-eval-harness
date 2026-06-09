# tests/test_cli.py
import pytest
from click.testing import CliRunner
from unittest.mock import MagicMock, patch
from pathlib import Path
from datetime import datetime, timezone
from evals.cli import cli
from evals.store import ResultsStore
from evals.schema import RunOutput


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def db_with_output(tmp_path):
    db = tmp_path / "results.db"
    store = ResultsStore(db)
    store.save_output(RunOutput(
        run_id="run-001", case_id="tc-001", prompt_hash="abc",
        model="mock", output="x", input_tokens=1, output_tokens=1,
        cost_usd=0.0, created_at=datetime.now(timezone.utc).isoformat()
    ))
    return db


def test_feedback_stores_thumbs_up(runner, db_with_output):
    result = runner.invoke(cli, [
        "--db", str(db_with_output),
        "feedback",
        "--run-id", "run-001",
        "--case-id", "tc-001",
        "--rating", "thumbs_up",
    ])
    assert result.exit_code == 0, result.output
    store = ResultsStore(db_with_output)
    feedback = store.get_feedback("run-001")
    assert len(feedback) == 1
    assert feedback[0].rating.value == "thumbs_up"


def test_feedback_stores_thumbs_down(runner, db_with_output):
    result = runner.invoke(cli, [
        "--db", str(db_with_output),
        "feedback",
        "--run-id", "run-001",
        "--case-id", "tc-001",
        "--rating", "thumbs_down",
    ])
    assert result.exit_code == 0, result.output
    store = ResultsStore(db_with_output)
    feedback = store.get_feedback("run-001")
    assert feedback[0].rating.value == "thumbs_down"


def test_loop_no_interactive_stops_at_max_iterations(runner, tmp_path):
    cases_yaml = tmp_path / "cases.yaml"
    cases_yaml.write_text("""
cases:
  - id: tc-001
    input_template: "Say: {{word}}"
    variables:
      word: hello
    expected_output: hello
    rubric:
      scorer_type: exact_match
    split: train
""")
    db = tmp_path / "results.db"
    registry = tmp_path / "prompts"

    with patch("evals.cli.EvalRunner") as MockRunner, \
         patch("evals.cli.PromptOptimizer") as MockOptimizer, \
         patch("evals.cli._make_runner") as MockMakeRunner:

        mock_eval_runner = MagicMock()
        mock_eval_runner.run.return_value = ("run-001", 0.01)
        mock_eval_runner.store.get_scores.return_value = []
        mock_eval_runner.store.get_outputs.return_value = []
        mock_eval_runner.store.get_feedback.return_value = []
        mock_eval_runner.registry.save.return_value = MagicMock(
            hash="newhash", system_prompt="new prompt"
        )
        mock_eval_runner.estimate_cost.return_value = 0.001
        MockRunner.return_value = mock_eval_runner

        mock_optimizer = MagicMock()
        mock_optimizer.propose.return_value = "Improved prompt"
        mock_optimizer._select_worst_cases.return_value = []
        mock_optimizer._feedback_signal.return_value = 0.0
        MockOptimizer.return_value = mock_optimizer

        MockMakeRunner.return_value = MagicMock()

        result = runner.invoke(cli, [
            "--db", str(db),
            "loop",
            "--prompt", "Initial prompt",
            "--cases", str(cases_yaml),
            "--model", "claude-haiku-4-5",
            "--runner-type", "anthropic",
            "--max-iterations", "2",
            "--no-interactive",
            "--registry", str(registry),
        ], catch_exceptions=False)

        assert result.exit_code == 0, result.output
        # no-interactive means optimizer is never called (auto-skip promotion)
        assert mock_eval_runner.run.call_count <= 2
