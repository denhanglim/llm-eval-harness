# evals/runner.py
import hashlib
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from evals.registry import PromptRegistry
from evals.schema import PromptVersion, RunOutput, Score, ScoreType, Split, TestCase
from evals.scorers import SCORER_MAP
from evals.store import ResultsStore


def _cache_key(model: str, system_prompt: str, user_message: str) -> str:
    payload = "\x1f".join((model, system_prompt, user_message))
    return hashlib.sha256(payload.encode()).hexdigest()[:32]


def estimate_run_cost(
    cases: list[TestCase],
    runner,
    system_prompt: str = "",
    max_output_tokens: int = 512,
) -> float:
    """Upper-bound estimate: rendered input at ~4 chars/token plus an assumed
    max_output_tokens of output per case."""
    total = 0.0
    for case in cases:
        try:
            rendered = case.render_input()
        except KeyError:
            rendered = case.input_template
        input_tokens = (len(system_prompt) + len(rendered)) // 4 + 16
        total += runner.estimate_cost(input_tokens, max_output_tokens)
    return total


class EvalRunner:
    def __init__(self, store_path: Path, registry_path: Path):
        self.store = ResultsStore(store_path)
        self.registry = PromptRegistry(registry_path)

    def estimate_cost(
        self,
        cases: list[TestCase],
        runner,
        system_prompt: str = "",
        max_output_tokens: int = 512,
    ) -> float:
        return estimate_run_cost(cases, runner, system_prompt, max_output_tokens)

    def run(
        self,
        cases: list[TestCase],
        runner,
        prompt_version: PromptVersion,
        allow_holdout: bool = False,
        *,
        concurrency: int = 4,
        budget: Optional[float] = None,
        use_cache: bool = True,
        kind: str = "eval",
        on_case_done: Optional[Callable[[dict], None]] = None,
    ) -> tuple[str, float]:
        holdout_cases = [c for c in cases if c.split == Split.HOLDOUT]
        if holdout_cases and not allow_holdout:
            raise ValueError(
                f"Run contains {len(holdout_cases)} holdout case(s). "
                "Pass allow_holdout=True explicitly to run against the holdout set."
            )

        run_id = str(uuid.uuid4())[:8]
        self.store.save_run_meta(
            run_id, kind=kind, prompt_hash=prompt_version.hash, model=runner.model
        )

        lock = threading.Lock()
        state = {"cost": 0.0, "aborted": False}

        def execute(case: TestCase):
            # Budget gate: stop launching new completions once spend crosses
            # the budget. Calls already in flight still complete and bill.
            with lock:
                if state["aborted"] or (
                    budget is not None and state["cost"] >= budget
                ):
                    state["aborted"] = True
                    return None

            user_message = case.render_input()
            key = _cache_key(runner.model, prompt_version.system_prompt, user_message)
            cached = False
            error: Optional[str] = None

            hit = self.store.cache_get(key) if use_cache else None
            if hit is not None:
                output_text, in_tok, out_tok = hit
                cached = True
                cost = 0.0
            else:
                try:
                    output_text, in_tok, out_tok = runner.complete(
                        prompt_version.system_prompt, user_message
                    )
                    self.store.cache_put(key, runner.model, output_text, in_tok, out_tok)
                except Exception as exc:
                    output_text, in_tok, out_tok = f"[ERROR] {exc}", 0, 0
                    error = str(exc)
                cost = runner.estimate_cost(in_tok, out_tok)
            with lock:
                state["cost"] += cost

            if error is None:
                kwargs = {}
                if case.rubric.scorer_type == ScoreType.LLM_JUDGE:
                    kwargs["tested_model"] = runner.model
                scorer = SCORER_MAP[case.rubric.scorer_type](**kwargs)
                try:
                    score = scorer.score(run_id, case, output_text)
                except Exception as exc:
                    score = Score(
                        run_id=run_id, case_id=case.id,
                        scorer_type=case.rubric.scorer_type,
                        value=0.0, reasoning=f"scorer error: {exc}",
                    )
            else:
                score = Score(
                    run_id=run_id, case_id=case.id,
                    scorer_type=case.rubric.scorer_type,
                    value=0.0, reasoning=f"runner error: {error}",
                )
            return case, output_text, in_tok, out_tok, cost, cached, score

        with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
            futures = [pool.submit(execute, case) for case in cases]
            for future in as_completed(futures):
                item = future.result()
                if item is None:
                    continue
                case, output_text, in_tok, out_tok, cost, cached, score = item
                self.store.save_output(RunOutput(
                    run_id=run_id,
                    case_id=case.id,
                    prompt_hash=prompt_version.hash,
                    model=runner.model,
                    output=output_text,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    cost_usd=cost,
                    created_at=datetime.now(timezone.utc).isoformat(),
                    cached=cached,
                    input=case.render_input(),
                ))
                self.store.save_score(score)
                if on_case_done:
                    on_case_done({
                        "case_id": case.id,
                        "score": score.value,
                        "cost": cost,
                        "cached": cached,
                        "output": output_text,
                    })

        self.store.update_run_status(
            run_id, "aborted_budget" if state["aborted"] else "completed"
        )
        return run_id, state["cost"]
