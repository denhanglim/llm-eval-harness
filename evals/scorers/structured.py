# evals/scorers/structured.py
import json
import jsonschema
from evals.schema import Score, ScoreType, TestCase


class StructuredOutputScorer:
    def score(self, run_id: str, case: TestCase, output: str) -> Score:
        try:
            parsed = json.loads(output)
        except (json.JSONDecodeError, ValueError):
            return Score(
                run_id=run_id, case_id=case.id,
                scorer_type=ScoreType.STRUCTURED,
                value=0.0, reasoning="Output is not valid JSON"
            )
        schema = case.rubric.json_schema or {}
        try:
            jsonschema.validate(parsed, schema)
            return Score(
                run_id=run_id, case_id=case.id,
                scorer_type=ScoreType.STRUCTURED, value=1.0
            )
        except jsonschema.ValidationError as e:
            return Score(
                run_id=run_id, case_id=case.id,
                scorer_type=ScoreType.STRUCTURED,
                value=0.0, reasoning=e.message
            )
