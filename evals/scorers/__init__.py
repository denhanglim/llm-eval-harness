# evals/scorers/__init__.py
from evals.scorers.exact import ExactMatchScorer
from evals.scorers.semantic import SemanticScorer
from evals.scorers.llm_judge import LLMJudgeScorer
from evals.scorers.structured import StructuredOutputScorer
from evals.schema import ScoreType

SCORER_MAP = {
    ScoreType.EXACT_MATCH: ExactMatchScorer,
    ScoreType.SEMANTIC: SemanticScorer,
    ScoreType.LLM_JUDGE: LLMJudgeScorer,
    ScoreType.STRUCTURED: StructuredOutputScorer,
}

__all__ = ["ExactMatchScorer", "SemanticScorer", "LLMJudgeScorer", "StructuredOutputScorer", "SCORER_MAP"]
