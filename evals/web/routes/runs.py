from dataclasses import asdict
from fastapi import APIRouter, Depends, HTTPException
from evals.web.deps import get_store
from evals.store import ResultsStore

router = APIRouter()


@router.get("/api/runs")
def list_runs(store: ResultsStore = Depends(get_store)):
    return store.list_runs()


@router.get("/api/runs/{run_id}")
def get_run(run_id: str, store: ResultsStore = Depends(get_store)):
    outputs = store.get_outputs(run_id)
    if not outputs:
        raise HTTPException(status_code=404, detail=f"Run {run_id!r} not found")
    scores = store.get_scores(run_id)
    feedback = store.get_feedback(run_id)
    return {
        "run_id": run_id,
        "meta": store.get_run_meta(run_id),
        "outputs": [asdict(o) for o in outputs],
        "scores": [
            {**asdict(s), "scorer_type": s.scorer_type.value}
            for s in scores
        ],
        "feedback": [
            {**asdict(f), "rating": f.rating.value}
            for f in feedback
        ],
    }
