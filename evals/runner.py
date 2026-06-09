# evals/runner.py
import uuid
from datetime import datetime, timezone
from pathlib import Path
from evals.schema import TestCase, PromptVersion, RunOutput, Split
from evals.store import ResultsStore
from evals.registry import PromptRegistry
from evals.scorers import SCORER_MAP
from evals.schema import ScoreType


class EvalRunner:
    def __init__(self, store_path: Path, registry_path: Path):
        self.store = ResultsStore(store_path)
        self.registry = PromptRegistry(registry_path)

    def estimate_cost(self, cases: list[TestCase], runner) -> float:
        # rough estimate: ~200 input tokens + ~200 output tokens per case
        return len(cases) * runner.estimate_cost(200, 200)

    def run(
        self,
        cases: list[TestCase],
        runner,
        prompt_version: PromptVersion,
        allow_holdout: bool = False,
    ) -> tuple[str, float]:
        holdout_cases = [c for c in cases if c.split == Split.HOLDOUT]
        if holdout_cases and not allow_holdout:
            raise ValueError(
                f"Run contains {len(holdout_cases)} holdout case(s). "
                "Pass allow_holdout=True explicitly to run against the holdout set."
            )

        run_id = str(uuid.uuid4())[:8]
        total_cost = 0.0

        for case in cases:
            user_message = case.render_input()
            output_text, in_tok, out_tok = runner.complete(
                prompt_version.system_prompt, user_message
            )
            cost = runner.estimate_cost(in_tok, out_tok)
            total_cost += cost

            run_output = RunOutput(
                run_id=run_id,
                case_id=case.id,
                prompt_hash=prompt_version.hash,
                model=runner.model,
                output=output_text,
                input_tokens=in_tok,
                output_tokens=out_tok,
                cost_usd=cost,
                created_at=datetime.now(timezone.utc).isoformat(),
            )
            self.store.save_output(run_output)

            scorer_cls = SCORER_MAP[case.rubric.scorer_type]
            kwargs = {}
            if case.rubric.scorer_type == ScoreType.LLM_JUDGE:
                kwargs["tested_model"] = runner.model
            scorer = scorer_cls(**kwargs)
            score = scorer.score(run_id, case, output_text)
            self.store.save_score(score)

        return run_id, total_cost
