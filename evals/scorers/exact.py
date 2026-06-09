# evals/scorers/exact.py
from evals.schema import Score, ScoreType, TestCase


class ExactMatchScorer:
    def score(self, run_id: str, case: TestCase, output: str) -> Score:
        if case.expected_output is None:
            raise ValueError(
                f"Case {case.id} has no expected_output — cannot use ExactMatchScorer"
            )
        value = 1.0 if output.strip() == case.expected_output.strip() else 0.0
        return Score(run_id=run_id, case_id=case.id, scorer_type=ScoreType.EXACT_MATCH, value=value)
