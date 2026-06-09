# evals/scorers/llm_judge.py
import json
import anthropic
from typing import Optional
from evals.schema import Score, ScoreType, TestCase


_JUDGE_PROMPT = """You are evaluating an LLM output against an expected output.

Expected output:
{expected}

Actual output:
{actual}

Dimensions to evaluate: {dimensions}

Score the actual output on a 0.0–1.0 scale across these dimensions combined.
Respond with ONLY valid JSON: {{"score": <float>, "reasoning": "<one sentence>"}}"""


class LLMJudgeScorer:
    def __init__(self, tested_model: str, api_key: Optional[str] = None):
        self.tested_model = tested_model
        self._client = anthropic.Anthropic(api_key=api_key)

    def score(self, run_id: str, case: TestCase, output: str) -> Score:
        rubric = case.rubric
        if rubric.judge_model == self.tested_model:
            raise ValueError(
                f"judge_model must differ from tested model '{self.tested_model}'. "
                "Circular scoring invalidates results."
            )
        prompt = _JUDGE_PROMPT.format(
            expected=case.expected_output or "(none)",
            actual=output,
            dimensions=", ".join(rubric.dimensions) or "overall quality",
        )
        response = self._client.messages.create(
            model=rubric.judge_model,
            max_tokens=256,
            messages=[{"role": "user", "content": prompt}],
        )
        data = json.loads(response.content[0].text)
        return Score(
            run_id=run_id,
            case_id=case.id,
            scorer_type=ScoreType.LLM_JUDGE,
            value=float(data["score"]),
            reasoning=data.get("reasoning"),
        )
