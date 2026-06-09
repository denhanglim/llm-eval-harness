# tests/test_scorers.py
import pytest
from unittest.mock import patch, MagicMock
from evals.schema import Score, ScoringRubric, ScoreType, TestCase, Split
from evals.scorers.exact import ExactMatchScorer
from evals.scorers.semantic import SemanticScorer
from evals.scorers.llm_judge import LLMJudgeScorer
from evals.scorers.structured import StructuredOutputScorer


def _case(expected, rubric):
    return TestCase(
        id="tc-001", input_template="x", variables={},
        expected_output=expected, rubric=rubric, split=Split.TRAIN
    )


# --- ExactMatch ---

def test_exact_match_identical():
    scorer = ExactMatchScorer()
    rubric = ScoringRubric(scorer_type=ScoreType.EXACT_MATCH)
    case = _case("hello world", rubric)
    score = scorer.score("run-001", case, "hello world")
    assert score.value == 1.0


def test_exact_match_different():
    scorer = ExactMatchScorer()
    rubric = ScoringRubric(scorer_type=ScoreType.EXACT_MATCH)
    case = _case("hello world", rubric)
    score = scorer.score("run-001", case, "goodbye world")
    assert score.value == 0.0


def test_exact_match_no_expected_raises():
    scorer = ExactMatchScorer()
    rubric = ScoringRubric(scorer_type=ScoreType.EXACT_MATCH)
    case = _case(None, rubric)
    with pytest.raises(ValueError):
        scorer.score("run-001", case, "output")


# --- Semantic ---

def test_semantic_identical_text_scores_high():
    scorer = SemanticScorer()
    rubric = ScoringRubric(scorer_type=ScoreType.SEMANTIC)
    case = _case("The cat sat on the mat.", rubric)
    score = scorer.score("run-001", case, "The cat sat on the mat.")
    assert score.value > 0.95


def test_semantic_unrelated_text_scores_low():
    scorer = SemanticScorer()
    rubric = ScoringRubric(scorer_type=ScoreType.SEMANTIC)
    case = _case("The cat sat on the mat.", rubric)
    score = scorer.score("run-001", case, "Quantum physics equations differ.")
    assert score.value < 0.5


# --- LLMJudge ---

def test_llm_judge_rejects_same_model_as_tested():
    rubric = ScoringRubric(
        scorer_type=ScoreType.LLM_JUDGE,
        judge_model="claude-haiku-4-5",
        dimensions=["accuracy", "conciseness"]
    )
    case = _case("expected output", rubric)
    with pytest.raises(ValueError, match="judge_model must differ"):
        LLMJudgeScorer(tested_model="claude-haiku-4-5").score("run-001", case, "some output")


def test_llm_judge_calls_judge_model():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text='{"score": 0.8, "reasoning": "Good"}')]

    rubric = ScoringRubric(
        scorer_type=ScoreType.LLM_JUDGE,
        judge_model="claude-sonnet-4-6",
        dimensions=["accuracy"]
    )
    case = _case("expected output", rubric)

    with patch("evals.scorers.llm_judge.anthropic.Anthropic") as MockClient:
        MockClient.return_value.messages.create.return_value = mock_response
        scorer = LLMJudgeScorer(tested_model="claude-haiku-4-5")
        score = scorer.score("run-001", case, "some output")
        assert score.value == 0.8
        assert "Good" in score.reasoning


# --- StructuredOutput ---

def test_structured_valid_json_passes():
    scorer = StructuredOutputScorer()
    rubric = ScoringRubric(
        scorer_type=ScoreType.STRUCTURED,
        json_schema={
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"]
        }
    )
    case = _case(None, rubric)
    score = scorer.score("run-001", case, '{"name": "Alice"}')
    assert score.value == 1.0


def test_structured_invalid_json_fails():
    scorer = StructuredOutputScorer()
    rubric = ScoringRubric(
        scorer_type=ScoreType.STRUCTURED,
        json_schema={"type": "object", "required": ["name"]}
    )
    case = _case(None, rubric)
    score = scorer.score("run-001", case, "not json at all")
    assert score.value == 0.0


def test_structured_schema_mismatch_fails():
    scorer = StructuredOutputScorer()
    rubric = ScoringRubric(
        scorer_type=ScoreType.STRUCTURED,
        json_schema={
            "type": "object",
            "properties": {"age": {"type": "integer"}},
            "required": ["age"]
        }
    )
    case = _case(None, rubric)
    score = scorer.score("run-001", case, '{"name": "Alice"}')
    assert score.value == 0.0
