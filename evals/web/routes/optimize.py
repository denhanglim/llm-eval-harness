import json
import queue
import threading
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from evals.web.deps import get_store, get_registry

router = APIRouter()

# Module-level loop state — one loop at a time
_state: dict = {
    "running": False,
    "stop_requested": False,
    "decision_queue": queue.Queue(),
    "event_queue": queue.Queue(),
}


class LoopConfig(BaseModel):
    system_prompt: str
    cases_path: str = "examples/cases.yaml"
    model: str = "claude-haiku-4-5"
    runner_type: str = "anthropic"
    optimizer_model: str = "claude-sonnet-4-6"
    max_iterations: int = 5
    budget: Optional[float] = None


class PromoteRequest(BaseModel):
    prompt_hash: str


def _run_loop(config: LoopConfig, store_path, registry_path):
    """Background thread: runs the optimization loop, emits SSE events."""
    from pathlib import Path
    from evals.runner import EvalRunner
    from evals.optimizer import PromptOptimizer
    from evals.cli import _load_cases, _make_runner
    from evals.schema import Split, RunOutput, ScoreType
    from evals.scorers import SCORER_MAP

    q = _state["event_queue"]

    def emit(event_type: str, data: dict):
        q.put({"event": event_type, "data": data})

    try:
        eval_runner = EvalRunner(store_path=Path(store_path), registry_path=Path(registry_path))
        optimizer = PromptOptimizer(optimizer_model=config.optimizer_model)
        model_runner = _make_runner(config.runner_type, config.model)

        test_cases = _load_cases(config.cases_path)
        train_cases = [c for c in test_cases if c.split == Split.TRAIN]

        current_version = eval_runner.registry.save(config.system_prompt)
        total_cost = 0.0
        prev_avg: Optional[float] = None
        dry_streak = 0

        for iteration in range(1, config.max_iterations + 1):
            if _state["stop_requested"]:
                break
            if config.budget and total_cost >= config.budget:
                break

            run_id = str(uuid.uuid4())[:8]
            iter_cost = 0.0
            scores_list = []

            for case in train_cases:
                if _state["stop_requested"]:
                    break
                user_msg = case.render_input()
                out_text, in_tok, out_tok = model_runner.complete(
                    current_version.system_prompt, user_msg
                )
                cost = model_runner.estimate_cost(in_tok, out_tok)
                iter_cost += cost

                ro = RunOutput(
                    run_id=run_id, case_id=case.id,
                    prompt_hash=current_version.hash, model=model_runner.model,
                    output=out_text, input_tokens=in_tok, output_tokens=out_tok,
                    cost_usd=cost, created_at=datetime.now(timezone.utc).isoformat(),
                )
                eval_runner.store.save_output(ro)

                kwargs = {}
                if case.rubric.scorer_type == ScoreType.LLM_JUDGE:
                    kwargs["tested_model"] = model_runner.model
                scorer = SCORER_MAP[case.rubric.scorer_type](**kwargs)
                score = scorer.score(run_id, case, out_text)
                eval_runner.store.save_score(score)
                scores_list.append(score)

                emit("case_done", {
                    "case_id": case.id,
                    "score": score.value,
                    "cost": cost,
                    "output": out_text,
                })

            if _state["stop_requested"]:
                break

            total_cost += iter_cost
            avg_score = (
                sum(s.value for s in scores_list) / len(scores_list)
                if scores_list else 0.0
            )

            emit("iteration_done", {
                "iteration": iteration,
                "avg_score": avg_score,
                "prompt_hash": current_version.hash,
                "total_cost": total_cost,
            })

            # Plateau detection
            if prev_avg is not None:
                delta = avg_score - prev_avg
                if delta < 0.02:
                    dry_streak += 1
                    if dry_streak >= 2:
                        break
                else:
                    dry_streak = 0
            prev_avg = avg_score

            # Gather optimizer signal
            outputs = eval_runner.store.get_outputs(run_id)
            worst = optimizer._select_worst_cases(outputs, scores_list, n=5)
            fb_entries = eval_runner.store.get_feedback(run_id)
            fb_signal = optimizer._feedback_signal(fb_entries) if fb_entries else None

            if not worst and fb_signal is None:
                break

            new_prompt = optimizer.propose(current_version.system_prompt, worst, fb_signal)
            new_version = eval_runner.registry.save(
                new_prompt,
                parent_hash=current_version.hash,
                optimizer_notes=f"iter {iteration}, avg={avg_score:.3f}",
            )

            emit("propose", {
                "iteration": iteration,
                "new_prompt": new_prompt,
                "new_hash": new_version.hash,
                "worst_cases": [
                    {"case_id": o.case_id, "score": s.value}
                    for o, s in worst
                ],
            })

            # Wait for promote/skip/stop (up to 5 minutes)
            try:
                decision = _state["decision_queue"].get(timeout=300)
            except queue.Empty:
                break  # timeout → treat as skip

            if decision.get("action") == "promote" and decision.get("hash") == new_version.hash:
                current_version = new_version

        emit("done", {"total_cost": total_cost, "final_hash": current_version.hash})
    except Exception as exc:
        emit("error", {"message": str(exc)})
    finally:
        _state["running"] = False
        _state["stop_requested"] = False


@router.post("/api/optimize/start")
def start_optimize(config: LoopConfig, store=Depends(get_store), registry=Depends(get_registry)):
    if _state["running"]:
        raise HTTPException(status_code=409, detail="Loop already running")

    # Drain stale events and decisions from previous runs
    while not _state["event_queue"].empty():
        try:
            _state["event_queue"].get_nowait()
        except queue.Empty:
            break
    while not _state["decision_queue"].empty():
        try:
            _state["decision_queue"].get_nowait()
        except queue.Empty:
            break

    _state["running"] = True
    _state["stop_requested"] = False

    thread = threading.Thread(
        target=_run_loop,
        args=(config, store.path, registry.path),
        daemon=True,
    )
    thread.start()
    return {"status": "started"}


@router.get("/api/optimize/stream")
def stream_optimize():
    def generate():
        while True:
            try:
                event = _state["event_queue"].get(timeout=1.0)
                yield f"data: {json.dumps(event)}\n\n"
                if event["event"] in ("done", "error"):
                    break
            except queue.Empty:
                if not _state["running"]:
                    break
                yield ": keepalive\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@router.post("/api/optimize/promote")
def promote(req: PromoteRequest):
    _state["decision_queue"].put({"action": "promote", "hash": req.prompt_hash})
    return {"promoted": req.prompt_hash}


@router.post("/api/optimize/skip")
def skip_proposal():
    """Decline the pending proposal and let the loop continue."""
    _state["decision_queue"].put({"action": "skip"})
    return {"skipped": True}


@router.post("/api/optimize/stop")
def stop_optimize():
    _state["stop_requested"] = True
    # Unblock any waiting decision_queue.get() in the loop thread
    _state["decision_queue"].put({"action": "skip"})
    return {"stopped": True}
