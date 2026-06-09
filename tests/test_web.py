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
