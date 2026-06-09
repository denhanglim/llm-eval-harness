# tests/test_schema.py
from evals.schema import (
    TestCase, ScoringRubric, ScoreType, PromptVersion,
    RunOutput, Score, FeedbackEntry, FeedbackRating, Split
)


def test_test_case_template_render():
    rubric = ScoringRubric(scorer_type=ScoreType.EXACT_MATCH)
    case = TestCase(
        id="tc-001",
        input_template="Summarise: {{text}}",
        variables={"text": "Hello world"},
        expected_output="Hello world summary",
        rubric=rubric,
        split=Split.TRAIN,
    )
    assert case.render_input() == "Summarise: Hello world"


def test_test_case_missing_variable_raises():
    rubric = ScoringRubric(scorer_type=ScoreType.EXACT_MATCH)
    case = TestCase(
        id="tc-002",
        input_template="Summarise: {{text}}",
        variables={},
        expected_output=None,
        rubric=rubric,
        split=Split.TRAIN,
    )
    import pytest
    with pytest.raises(KeyError):
        case.render_input()


def test_prompt_version_hash_is_deterministic():
    v1 = PromptVersion.from_prompt("You are a helpful assistant.")
    v2 = PromptVersion.from_prompt("You are a helpful assistant.")
    assert v1.hash == v2.hash


def test_prompt_version_different_prompts_different_hashes():
    v1 = PromptVersion.from_prompt("Prompt A")
    v2 = PromptVersion.from_prompt("Prompt B")
    assert v1.hash != v2.hash
