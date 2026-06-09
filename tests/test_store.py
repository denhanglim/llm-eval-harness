import pytest
from evals.store import ResultsStore
from evals.schema import RunOutput, Score, FeedbackEntry, ScoreType, FeedbackRating


@pytest.fixture
def store(tmp_path):
    return ResultsStore(tmp_path / "results.db")


def test_save_and_load_output(store):
    output = RunOutput(
        run_id="run-001", case_id="tc-001", prompt_hash="abc123",
        model="claude-haiku-4-5", output="Hello", input_tokens=10,
        output_tokens=5, cost_usd=0.0001, created_at="2026-06-09T00:00:00Z"
    )
    store.save_output(output)
    results = store.get_outputs(run_id="run-001")
    assert len(results) == 1
    assert results[0].output == "Hello"


def test_save_and_load_score(store):
    score = Score(
        run_id="run-001", case_id="tc-001",
        scorer_type=ScoreType.EXACT_MATCH, value=1.0
    )
    store.save_score(score)
    scores = store.get_scores(run_id="run-001")
    assert len(scores) == 1
    assert scores[0].value == 1.0


def test_save_and_load_feedback(store):
    fb = FeedbackEntry(
        run_id="run-001", case_id="tc-001",
        rating=FeedbackRating.THUMBS_UP,
        created_at="2026-06-09T00:00:00Z"
    )
    store.save_feedback(fb)
    results = store.get_feedback(run_id="run-001")
    assert len(results) == 1
    assert results[0].rating == FeedbackRating.THUMBS_UP


def test_get_run_cost(store):
    for i, cost in enumerate([0.001, 0.002]):
        store.save_output(RunOutput(
            run_id="run-001", case_id=f"tc-{i:03d}", prompt_hash="abc",
            model="claude-haiku-4-5", output="x",
            input_tokens=100, output_tokens=50,
            cost_usd=cost, created_at="2026-06-09T00:00:00Z"
        ))
    assert abs(store.get_run_cost("run-001") - 0.003) < 1e-9


def test_get_scores_for_prompt(store):
    for i in range(3):
        store.save_output(RunOutput(
            run_id=f"run-{i}", case_id="tc-001", prompt_hash="hashA",
            model="claude-haiku-4-5", output="x", input_tokens=10,
            output_tokens=5, cost_usd=0.0, created_at="2026-06-09T00:00:00Z"
        ))
        store.save_score(Score(
            run_id=f"run-{i}", case_id="tc-001",
            scorer_type=ScoreType.EXACT_MATCH, value=float(i) / 2
        ))
    scores = store.get_scores_for_prompt("hashA")
    assert len(scores) == 3
