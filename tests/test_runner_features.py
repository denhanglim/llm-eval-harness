# tests/test_runner_features.py
"""Cache, budget abort, concurrency and run-metadata behaviour of EvalRunner."""
import threading
from unittest.mock import MagicMock

import pytest

from evals.runner import EvalRunner
from evals.schema import PromptVersion, ScoringRubric, ScoreType, Split, TestCase


@pytest.fixture
def tmp_runner(tmp_path):
    return EvalRunner(
        store_path=tmp_path / "results.db",
        registry_path=tmp_path / "prompts",
    )


def _case(case_id="tc-001"):
    return TestCase(
        id=case_id,
        input_template="Say: {{word}}",
        variables={"word": "hello"},
        expected_output="hello",
        rubric=ScoringRubric(scorer_type=ScoreType.EXACT_MATCH),
        split=Split.TRAIN,
    )


def _mock_model(output="hello", cost=0.01):
    r = MagicMock()
    r.complete.return_value = (output, 10, 5)
    r.estimate_cost.return_value = cost
    r.model = "mock-model"
    return r


def test_second_run_hits_cache(tmp_runner):
    version = PromptVersion.from_prompt("System")
    model = _mock_model()

    tmp_runner.run(cases=[_case()], runner=model, prompt_version=version)
    run2, cost2 = tmp_runner.run(cases=[_case()], runner=model, prompt_version=version)

    assert model.complete.call_count == 1  # second run served from cache
    assert cost2 == 0.0
    outputs = tmp_runner.store.get_outputs(run2)
    assert outputs[0].cached is True


def test_no_cache_flag_bypasses_cache(tmp_runner):
    version = PromptVersion.from_prompt("System")
    model = _mock_model()
    tmp_runner.run(cases=[_case()], runner=model, prompt_version=version)
    tmp_runner.run(cases=[_case()], runner=model, prompt_version=version, use_cache=False)
    assert model.complete.call_count == 2


def test_budget_aborts_run(tmp_runner):
    version = PromptVersion.from_prompt("System")
    model = _mock_model(cost=1.0)
    cases = [_case(f"tc-{i:03d}") for i in range(10)]

    run_id, cost = tmp_runner.run(
        cases=cases, runner=model, prompt_version=version,
        budget=2.0, concurrency=1, use_cache=False,
    )

    meta = tmp_runner.store.get_run_meta(run_id)
    assert meta["status"] == "aborted_budget"
    assert len(tmp_runner.store.get_outputs(run_id)) < 10


def test_run_metadata_recorded(tmp_runner):
    version = PromptVersion.from_prompt("System")
    run_id, _ = tmp_runner.run(
        cases=[_case()], runner=_mock_model(), prompt_version=version, kind="drift"
    )
    meta = tmp_runner.store.get_run_meta(run_id)
    assert meta["kind"] == "drift"
    assert meta["status"] == "completed"
    assert meta["prompt_hash"] == version.hash


def test_runner_error_recorded_not_raised(tmp_runner):
    version = PromptVersion.from_prompt("System")
    model = _mock_model()
    model.complete.side_effect = RuntimeError("api down")

    run_id, _ = tmp_runner.run(cases=[_case()], runner=model, prompt_version=version)

    outputs = tmp_runner.store.get_outputs(run_id)
    scores = tmp_runner.store.get_scores(run_id)
    assert outputs[0].output.startswith("[ERROR]")
    assert scores[0].value == 0.0
    assert "api down" in scores[0].reasoning


def test_concurrent_run_completes_all_cases(tmp_runner):
    version = PromptVersion.from_prompt("System")
    model = _mock_model()
    cases = [_case(f"tc-{i:03d}") for i in range(12)]
    run_id, _ = tmp_runner.run(
        cases=cases, runner=model, prompt_version=version, concurrency=6, use_cache=False
    )
    assert len(tmp_runner.store.get_outputs(run_id)) == 12


def test_on_case_done_callback(tmp_runner):
    version = PromptVersion.from_prompt("System")
    seen = []
    lock = threading.Lock()

    def cb(event):
        with lock:
            seen.append(event["case_id"])

    tmp_runner.run(
        cases=[_case("a"), _case("b")], runner=_mock_model(),
        prompt_version=version, on_case_done=cb,
    )
    assert sorted(seen) == ["a", "b"]
