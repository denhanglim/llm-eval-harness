# tests/test_web_v1.py
"""New v1 endpoints: summary, drift, prompt approve/reject."""
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from evals.registry import PromptRegistry
from evals.store import ResultsStore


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


def test_summary_empty(client):
    res = client.get("/api/summary")
    assert res.status_code == 200
    data = res.json()
    assert data["runs"] == 0
    assert data["prompts"] == 0
    assert data["total_cost"] == 0.0
    assert "costs" in data


def test_summary_with_demo_data(client, deps, tmp_path):
    store, registry, _ = deps
    from evals.demo import seed
    seed(store.path, registry.path)
    # Re-read through the same store object (seed opened its own connection).
    res = client.get("/api/summary")
    data = res.json()
    assert data["runs"] == 6
    assert data["prompts"] == 4
    assert data["candidates"] == 1
    assert data["total_cost"] > 0
    assert len(data["score_series"]) == 6


def test_drift_endpoint(client, deps):
    store, registry, _ = deps
    from evals.demo import seed
    seed(store.path, registry.path)
    res = client.get("/api/drift")
    assert res.status_code == 200
    report = res.json()
    assert len(report) == 1
    assert report[0]["delta"] is not None
    assert report[0]["delta"] < 0  # demo drift run regresses


def test_approve_and_reject_endpoints(client, deps):
    _, registry, _ = deps
    v = registry.save("Candidate prompt", origin="optimizer")
    assert v.status == "candidate"

    res = client.post(f"/api/prompts/{v.hash}/approve")
    assert res.status_code == 200
    assert res.json()["status"] == "approved"

    res = client.post(f"/api/prompts/{v.hash}/reject")
    assert res.json()["status"] == "rejected"

    res = client.post("/api/prompts/nope/approve")
    assert res.status_code == 404
