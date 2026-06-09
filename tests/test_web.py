import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from evals.store import ResultsStore
from evals.registry import PromptRegistry


@pytest.fixture
def deps(tmp_path):
    store = ResultsStore(tmp_path / "test.db")
    registry = PromptRegistry(tmp_path / "prompts")
    yield store, registry, Path("examples/cases.yaml")
    store._conn.close()


@pytest.fixture
def client(deps):
    store, registry, cases_path = deps
    from evals.web.app import app
    from evals.web import deps as dep_module

    app.dependency_overrides[dep_module.get_store] = lambda: store
    app.dependency_overrides[dep_module.get_registry] = lambda: registry
    app.dependency_overrides[dep_module.get_cases_path] = lambda: cases_path

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()


def test_app_starts(client):
    # FastAPI health: any unknown route returns 404 (not 500)
    res = client.get("/api/nonexistent")
    assert res.status_code == 404


from evals.schema import RunOutput, Score, ScoreType, FeedbackEntry, FeedbackRating


def test_get_runs_empty(client):
    res = client.get("/api/runs")
    assert res.status_code == 200
    assert res.json() == []


def test_get_runs_returns_summary(client, deps):
    store, _, _ = deps
    store.save_output(RunOutput(
        run_id="r1", case_id="c1", prompt_hash="abc", model="haiku",
        output="hi", input_tokens=10, output_tokens=5, cost_usd=0.001,
        created_at="2026-06-09T00:00:00+00:00"
    ))
    store.save_score(Score(run_id="r1", case_id="c1",
                           scorer_type=ScoreType.EXACT_MATCH, value=1.0))
    res = client.get("/api/runs")
    assert res.status_code == 200
    data = res.json()
    assert len(data) == 1
    assert data[0]["run_id"] == "r1"
    assert data[0]["avg_score"] == pytest.approx(1.0)


def test_get_run_detail(client, deps):
    store, _, _ = deps
    store.save_output(RunOutput(
        run_id="r1", case_id="c1", prompt_hash="abc", model="haiku",
        output="hello", input_tokens=10, output_tokens=5, cost_usd=0.001,
        created_at="2026-06-09T00:00:00+00:00"
    ))
    store.save_score(Score(run_id="r1", case_id="c1",
                           scorer_type=ScoreType.EXACT_MATCH, value=0.8))
    res = client.get("/api/runs/r1")
    assert res.status_code == 200
    data = res.json()
    assert data["run_id"] == "r1"
    assert len(data["outputs"]) == 1
    assert len(data["scores"]) == 1
    assert data["outputs"][0]["output"] == "hello"
    assert data["scores"][0]["value"] == pytest.approx(0.8)
    assert data["feedback"] == []


def test_get_run_detail_404(client):
    res = client.get("/api/runs/nonexistent")
    assert res.status_code == 404


def test_get_cases(client):
    res = client.get("/api/cases")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert "id" in data[0]
    assert "split" in data[0]
    assert "rubric" in data[0]


def test_put_cases_roundtrip(client, deps, tmp_path):
    store, registry, _ = deps
    cases_yaml = tmp_path / "cases.yaml"
    cases_yaml.write_text(
        "cases:\n"
        "  - id: tc-001\n"
        "    input_template: 'Hello {{name}}'\n"
        "    variables: {name: World}\n"
        "    expected_output: null\n"
        "    rubric:\n"
        "      scorer_type: exact_match\n"
        "    split: train\n"
        "    tags: []\n"
    )
    from evals.web.app import app
    from evals.web import deps as dep_module
    app.dependency_overrides[dep_module.get_cases_path] = lambda: cases_yaml

    payload = [{
        "id": "tc-001",
        "input_template": "Goodbye {{name}}",
        "variables": {"name": "World"},
        "expected_output": None,
        "rubric": {"scorer_type": "exact_match"},
        "split": "train",
        "tags": [],
    }]
    res = client.put("/api/cases", json=payload)
    assert res.status_code == 200
    assert res.json()["saved"] == 1

    res2 = client.get("/api/cases")
    assert res2.json()[0]["input_template"] == "Goodbye {{name}}"


def test_post_feedback(client, deps):
    store, _, _ = deps
    store.save_output(RunOutput(
        run_id="r1", case_id="c1", prompt_hash="abc", model="haiku",
        output="hi", input_tokens=5, output_tokens=5, cost_usd=0.0,
        created_at="2026-06-09T00:00:00+00:00"
    ))
    res = client.post("/api/feedback", json={
        "run_id": "r1",
        "case_id": "c1",
        "rating": "thumbs_up",
        "notes": "great output",
    })
    assert res.status_code == 200
    assert res.json()["saved"] is True

    entries = store.get_feedback("r1")
    assert len(entries) == 1
    assert entries[0].rating.value == "thumbs_up"
    assert entries[0].notes == "great output"


def test_post_feedback_invalid_rating(client):
    res = client.post("/api/feedback", json={
        "run_id": "r1", "case_id": "c1", "rating": "bad_value"
    })
    assert res.status_code == 422


def test_get_prompts_empty(client):
    res = client.get("/api/prompts")
    assert res.status_code == 200
    assert res.json() == []


def test_get_prompts_and_lineage(client, deps):
    _, registry, _ = deps
    v1 = registry.save("Be concise.")
    v2 = registry.save("Be concise and accurate.", parent_hash=v1.hash, optimizer_notes="iter 1")

    res = client.get("/api/prompts")
    assert res.status_code == 200
    hashes = {p["hash"] for p in res.json()}
    assert v1.hash in hashes
    assert v2.hash in hashes

    res2 = client.get(f"/api/prompts/{v2.hash}/lineage")
    assert res2.status_code == 200
    chain = res2.json()
    assert len(chain) == 2
    assert chain[0]["hash"] == v2.hash
    assert chain[1]["hash"] == v1.hash


def test_get_lineage_404(client):
    res = client.get("/api/prompts/nonexistent/lineage")
    assert res.status_code == 404


def test_optimize_start_returns_started(client):
    res = client.post("/api/optimize/start", json={
        "system_prompt": "Be helpful.",
        "cases_path": "examples/cases.yaml",
        "model": "claude-haiku-4-5",
        "runner_type": "anthropic",
        "optimizer_model": "claude-sonnet-4-6",
        "max_iterations": 1,
        "budget": None,
    })
    # Route exists and validates input — may return 200 or 409 if loop is already running
    assert res.status_code in (200, 409)


def test_optimize_stop_when_idle(client):
    res = client.post("/api/optimize/stop")
    assert res.status_code == 200
    assert res.json()["stopped"] is True


def test_optimize_promote_when_idle(client):
    res = client.post("/api/optimize/promote", json={"prompt_hash": "abc123"})
    assert res.status_code == 200
    assert res.json()["promoted"] == "abc123"
