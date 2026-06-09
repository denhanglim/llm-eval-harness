# tests/test_runner.py
import pytest
from unittest.mock import MagicMock
from pathlib import Path
from evals.runner import EvalRunner
from evals.schema import TestCase, ScoringRubric, ScoreType, Split, PromptVersion


@pytest.fixture
def tmp_runner(tmp_path):
    return EvalRunner(
        store_path=tmp_path / "results.db",
        registry_path=tmp_path / "prompts",
    )


def _make_case(case_id="tc-001", split=Split.TRAIN):
    return TestCase(
        id=case_id,
        input_template="Say: {{word}}",
        variables={"word": "hello"},
        expected_output="hello",
        rubric=ScoringRubric(scorer_type=ScoreType.EXACT_MATCH),
        split=split,
    )


def _mock_runner(output="hello"):
    r = MagicMock()
    r.complete.return_value = (output, 10, 5)
    r.estimate_cost.return_value = 0.001
    r.model = "mock-model"
    return r


def test_run_returns_run_id_and_cost(tmp_runner):
    version = PromptVersion.from_prompt("You are a repeater.")
    run_id, cost = tmp_runner.run(
        cases=[_make_case()],
        runner=_mock_runner(),
        prompt_version=version,
    )
    assert run_id is not None
    assert cost > 0.0


def test_run_stores_outputs_and_scores(tmp_runner):
    version = PromptVersion.from_prompt("You are a repeater.")
    run_id, _ = tmp_runner.run(
        cases=[_make_case()],
        runner=_mock_runner("hello"),
        prompt_version=version,
    )
    outputs = tmp_runner.store.get_outputs(run_id)
    scores = tmp_runner.store.get_scores(run_id)
    assert len(outputs) == 1
    assert len(scores) == 1
    assert scores[0].value == 1.0  # "hello" == "hello" exact match


def test_run_rejects_holdout_when_not_allowed(tmp_runner):
    version = PromptVersion.from_prompt("System")
    with pytest.raises(ValueError, match="holdout"):
        tmp_runner.run(
            cases=[_make_case(split=Split.HOLDOUT)],
            runner=_mock_runner(),
            prompt_version=version,
            allow_holdout=False,
        )


def test_run_allows_holdout_when_flag_set(tmp_runner):
    version = PromptVersion.from_prompt("System")
    run_id, cost = tmp_runner.run(
        cases=[_make_case(split=Split.HOLDOUT)],
        runner=_mock_runner("hello"),
        prompt_version=version,
        allow_holdout=True,
    )
    assert run_id is not None


def test_estimate_cost(tmp_runner):
    cases = [_make_case(f"tc-{i:03d}") for i in range(5)]
    estimate = tmp_runner.estimate_cost(cases, _mock_runner())
    assert estimate > 0.0
