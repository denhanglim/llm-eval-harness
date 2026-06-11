# tests/test_registry_status.py
"""Human-gate statuses on the prompt registry."""
import pytest

from evals.registry import PromptRegistry


@pytest.fixture
def registry(tmp_path):
    return PromptRegistry(tmp_path / "prompts")


def test_human_prompt_is_approved_by_default(registry):
    v = registry.save("Hand-written prompt")
    assert v.origin == "human"
    assert v.status == "approved"


def test_optimizer_prompt_is_candidate_by_default(registry):
    v = registry.save("Proposed prompt", origin="optimizer")
    assert v.origin == "optimizer"
    assert v.status == "candidate"


def test_approve_and_reject(registry):
    v = registry.save("Proposed prompt", origin="optimizer")
    approved = registry.approve(v.hash)
    assert approved.status == "approved"
    assert registry.load(v.hash).status == "approved"

    rejected = registry.reject(v.hash)
    assert rejected.status == "rejected"


def test_set_status_validates(registry):
    v = registry.save("Prompt")
    with pytest.raises(ValueError):
        registry.set_status(v.hash, "not-a-status")


def test_old_registry_files_without_status_load(registry):
    # Simulate a registry file written before status/origin existed.
    v = registry.save("Legacy prompt")
    path = registry._file(v.hash)
    import json
    data = json.loads(path.read_text())
    del data["status"]
    del data["origin"]
    path.write_text(json.dumps(data))

    loaded = registry.load(v.hash)
    assert loaded.origin == "human"
    assert loaded.status == "candidate"  # dataclass default


def test_lexical_fallback_semantic_scorer(monkeypatch):
    from evals.scorers.semantic import SemanticScorer, lexical_f1
    monkeypatch.setenv("EVAL_EMBED_BACKEND", "lexical")
    from evals.schema import ScoringRubric, ScoreType, TestCase, Split

    case = TestCase(
        id="tc", input_template="x", variables={},
        expected_output="The cat sat on the mat.",
        rubric=ScoringRubric(scorer_type=ScoreType.SEMANTIC), split=Split.TRAIN,
    )
    scorer = SemanticScorer()
    identical = scorer.score("r", case, "The cat sat on the mat.")
    assert identical.value > 0.95
    assert "lexical" in identical.reasoning

    unrelated = scorer.score("r", case, "Quantum physics equations differ.")
    assert unrelated.value < 0.1

    assert lexical_f1("", "") == 1.0
    assert lexical_f1("abc", "") == 0.0
